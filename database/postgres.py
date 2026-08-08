import json
import psycopg2
from psycopg2.extras import Json, execute_values

from config.settings import DB_CONFIG, PIPELINE_VERSION
from models.article import Article
from models.extracted_signal import ExtractedSignalRow
from models.sentence import ArticleSentence
from scoring.signal_buckets import bucket_scores


class PostgresDB:
    """lead_intelligence — same DB as semantic-news-scraper."""

    def __init__(self, config=None):
        self.conn = psycopg2.connect(**(config or DB_CONFIG))
        self.cur = self.conn.cursor()

    # ------------------------------------------------------------------
    # READ
    # ------------------------------------------------------------------

    def get_articles(self, limit=None, company_id=None, skip_processed=False):
        query = """
            SELECT
                a.article_id,
                a.company_id,
                a.title,
                a.article_text,
                a.semantic,
                a.product_name,
                a.source,
                a.publication_date
            FROM articles a
        """
        clauses = []
        params: list = []

        if skip_processed:
            clauses.append(
                """
                NOT EXISTS (
                    SELECT 1 FROM article_sentences s
                    WHERE s.article_id = a.article_id
                )
                """
            )

        if company_id:
            clauses.append("a.company_id = %s")
            params.append(company_id)

        if clauses:
            query += " WHERE " + " AND ".join(clauses)

        query += " ORDER BY a.publication_date DESC NULLS LAST, a.article_id"

        if limit:
            query += " LIMIT %s"
            params.append(limit)

        self.cur.execute(query, tuple(params))
        return [self._row_to_article(row) for row in self.cur.fetchall()]

    def get_article_count(self, company_id=None):
        if company_id:
            self.cur.execute(
                "SELECT COUNT(*) FROM articles WHERE company_id = %s",
                (company_id,),
            )
        else:
            self.cur.execute("SELECT COUNT(*) FROM articles")
        return self.cur.fetchone()[0]

    def get_companies(self):
        self.cur.execute(
            """
            SELECT company_id, company_name, industry_group
            FROM companies
            ORDER BY company_name
            """
        )
        return [
            {
                "company_id": str(row[0]),
                "company_name": row[1],
                "industry_group": row[2],
            }
            for row in self.cur.fetchall()
        ]

    # ------------------------------------------------------------------
    # SENTENCES
    # ------------------------------------------------------------------

    def delete_sentences_for_article(self, article_id: str):
        self.cur.execute(
            "DELETE FROM article_sentences WHERE article_id = %s",
            (article_id,),
        )
        self.conn.commit()

    def save_sentences(self, sentences: list[ArticleSentence]) -> list[ArticleSentence]:
        if not sentences:
            return []

        for article_id in {s.article_id for s in sentences}:
            self.delete_sentences_for_article(article_id)

        rows = [
            (s.article_id, s.company_id, s.sentence_index, s.sentence_text, s.char_count or len(s.sentence_text))
            for s in sentences
        ]

        execute_values(
            self.cur,
            """
            INSERT INTO article_sentences
                (article_id, company_id, sentence_index, sentence_text, char_count)
            VALUES %s
            RETURNING sentence_id, article_id, sentence_index
            """,
            rows,
            page_size=500,
        )
        returned = self.cur.fetchall()
        self.conn.commit()

        id_map = {(str(aid), idx): sid for sid, aid, idx in returned}
        for s in sentences:
            s.sentence_id = id_map.get((s.article_id, s.sentence_index))
        return sentences

    def get_sentences_for_article(self, article_id: str) -> list[ArticleSentence]:
        self.cur.execute(
            """
            SELECT sentence_id, article_id, company_id, sentence_index, sentence_text, char_count
            FROM article_sentences
            WHERE article_id = %s
            ORDER BY sentence_index
            """,
            (article_id,),
        )
        return [
            ArticleSentence(
                sentence_id=row[0],
                article_id=str(row[1]),
                company_id=str(row[2]),
                sentence_index=row[3],
                sentence_text=row[4],
                char_count=row[5] or 0,
            )
            for row in self.cur.fetchall()
        ]

    def get_articles_with_sentences(self, limit=None, relevant_only=False) -> list[str]:
        query = """
            SELECT DISTINCT s.article_id
            FROM article_sentences s
        """
        if relevant_only:
            query += """
            JOIN article_relevance r ON r.article_id = s.article_id
            WHERE r.is_relevant = TRUE
            """
        query += " ORDER BY s.article_id"
        if limit:
            query += " LIMIT %s"
            self.cur.execute(query, (limit,) if limit else ())
        else:
            self.cur.execute(query)
        return [str(row[0]) for row in self.cur.fetchall()]

    def get_article_extraction_context(self, article_id: str) -> dict | None:
        self.cur.execute(
            """
            SELECT
                a.article_id,
                a.company_id,
                a.title,
                a.article_text,
                a.semantic,
                a.product_name,
                a.source,
                a.publication_date,
                c.company_name
            FROM articles a
            JOIN companies c ON c.company_id = a.company_id
            WHERE a.article_id = %s
            """,
            (article_id,),
        )
        row = self.cur.fetchone()
        if not row:
            return None
        return {
            "article_id": str(row[0]),
            "company_id": str(row[1]),
            "title": row[2] or "",
            "article_text": row[3] or "",
            "semantic": row[4] or "",
            "product_name": row[5] or "",
            "source": row[6] or "",
            "publication_date": str(row[7]) if row[7] else "",
            "company_name": row[8] or "",
        }

    def save_article_relevance(
        self,
        article_id: str,
        company_id: str,
        is_relevant: bool,
        relevance_score: float,
        mention_count: int,
        title_match: bool,
        lead_match: bool,
        reject_reason: str | None,
        reasons: list[str],
        pipeline_version: str | None = None,
    ):
        self.cur.execute(
            """
            INSERT INTO article_relevance (
                article_id, company_id, is_relevant, relevance_score,
                mention_count, title_match, lead_match,
                reject_reason, reasons, pipeline_version
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (article_id)
            DO UPDATE SET
                is_relevant = EXCLUDED.is_relevant,
                relevance_score = EXCLUDED.relevance_score,
                mention_count = EXCLUDED.mention_count,
                title_match = EXCLUDED.title_match,
                lead_match = EXCLUDED.lead_match,
                reject_reason = EXCLUDED.reject_reason,
                reasons = EXCLUDED.reasons,
                pipeline_version = EXCLUDED.pipeline_version,
                assessed_at = NOW()
            """,
            (
                article_id,
                company_id,
                is_relevant,
                relevance_score,
                mention_count,
                title_match,
                lead_match,
                reject_reason,
                Json(reasons),
                pipeline_version or PIPELINE_VERSION,
            ),
        )
        self.conn.commit()

    def get_article_relevance(self, article_id: str) -> dict | None:
        self.cur.execute(
            """
            SELECT is_relevant, relevance_score, reject_reason, reasons
            FROM article_relevance
            WHERE article_id = %s
            """,
            (article_id,),
        )
        row = self.cur.fetchone()
        if not row:
            return None
        return {
            "is_relevant": row[0],
            "relevance_score": float(row[1]),
            "reject_reason": row[2],
            "reasons": row[3],
        }

    def clear_extraction_for_article(self, article_id: str, pipeline_version: str | None = None):
        """Remove signals/scores when an article is marked irrelevant."""
        version = pipeline_version or PIPELINE_VERSION
        self.cur.execute("DELETE FROM extracted_signals WHERE article_id = %s", (article_id,))
        self.cur.execute(
            "DELETE FROM article_signal_scores WHERE article_id = %s AND pipeline_version = %s",
            (article_id, version),
        )
        self.conn.commit()

    def get_company_article_results(self, company_id: str):
        from scoring.company_aggregator import ArticleResult

        self.cur.execute(
            """
            SELECT
                ass.article_id,
                ass.article_score,
                a.publication_date
            FROM article_signal_scores ass
            JOIN articles a ON a.article_id = ass.article_id
            LEFT JOIN article_relevance ar ON ar.article_id = ass.article_id
            WHERE ass.company_id = %s
              AND (ar.is_relevant IS NULL OR ar.is_relevant = TRUE)
            """,
            (company_id,),
        )
        article_rows = self.cur.fetchall()
        results = []

        for article_id, art_score, pub_date in article_rows:
            self.cur.execute(
                """
                SELECT canonical_signal, MAX(confidence)
                FROM extracted_signals
                WHERE article_id = %s
                GROUP BY canonical_signal
                """,
                (str(article_id),),
            )
            signal_scores = {row[0]: float(row[1]) for row in self.cur.fetchall()}
            results.append(
                ArticleResult(
                    article_id=str(article_id),
                    article_score=float(art_score),
                    publication_date=str(pub_date) if pub_date else None,
                    signal_scores=signal_scores,
                )
            )
        return results

    def get_top_evidence_for_company(self, company_id: str, limit: int = 10) -> list[dict]:
        self.cur.execute(
            """
            SELECT
                article_id,
                canonical_signal,
                confidence,
                evidence,
                business_event,
                technology_context
            FROM extracted_signals
            WHERE company_id = %s
            ORDER BY confidence DESC
            LIMIT %s
            """,
            (company_id, limit),
        )
        return [
            {
                "article_id": str(row[0]),
                "signal": row[1],
                "confidence": float(row[2]),
                "evidence": row[3],
                "business_event": row[4],
                "technology_context": row[5],
            }
            for row in self.cur.fetchall()
        ]

    # ------------------------------------------------------------------
    # EXTRACTED SIGNALS
    # ------------------------------------------------------------------

    def delete_signals_for_article(self, article_id: str, pipeline_version: str | None = None):
        self.cur.execute(
            """
            DELETE FROM extracted_signals
            WHERE article_id = %s AND pipeline_version = %s
            """,
            (article_id, pipeline_version or PIPELINE_VERSION),
        )
        self.conn.commit()

    def save_extracted_signals(self, signals: list[ExtractedSignalRow]) -> int:
        if not signals:
            return 0

        version = signals[0].pipeline_version
        for article_id in {s.article_id for s in signals}:
            self.delete_signals_for_article(article_id, version)

        rows = [
            (
                s.sentence_id,
                s.article_id,
                s.company_id,
                s.business_event,
                s.technology_context,
                s.canonical_signal,
                s.commitment,
                s.confidence,
                s.evidence,
                s.event_score,
                s.tech_score,
                s.subject_score,
                s.pipeline_version,
            )
            for s in signals
        ]
        execute_values(
            self.cur,
            """
            INSERT INTO extracted_signals (
                sentence_id, article_id, company_id,
                business_event, technology_context, canonical_signal,
                commitment, confidence, evidence,
                event_score, tech_score, subject_score, pipeline_version
            ) VALUES %s
            """,
            rows,
            page_size=500,
        )
        self.conn.commit()
        return len(rows)

    # ------------------------------------------------------------------
    # SCORES
    # ------------------------------------------------------------------

    def save_article_score(
        self,
        article_id: str,
        company_id: str,
        article_score: float,
        signal_count: int,
        pipeline_version: str | None = None,
    ):
        version = pipeline_version or PIPELINE_VERSION
        self.cur.execute(
            """
            INSERT INTO article_signal_scores
                (article_id, company_id, article_score, signal_count, pipeline_version)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (article_id, pipeline_version)
            DO UPDATE SET
                article_score = EXCLUDED.article_score,
                signal_count = EXCLUDED.signal_count,
                scored_at = NOW()
            """,
            (article_id, company_id, article_score, signal_count, version),
        )
        self.conn.commit()

    def save_company_signals(
        self,
        company_id: str,
        company_score: float,
        signal_breakdown: dict[str, float],
        article_count: int,
        top_evidence: list[dict] | None = None,
        ibm_product_scores: dict[str, float] | None = None,
        pipeline_version: str | None = None,
    ):
        """
        Write company-level output to the existing `signals` table.
        Full detail lives in signal_metadata jsonb; five columns are bucket summaries.
        """
        version = pipeline_version or PIPELINE_VERSION
        buckets = bucket_scores(signal_breakdown)

        metadata = {
            "pipeline_version": version,
            "company_score": round(company_score, 3),
            "news_signal_score": round(company_score * 100),
            "article_count": article_count,
            "signal_scores": signal_breakdown,
            "ibm_product_scores": ibm_product_scores or {},
            "top_evidence": top_evidence or [],
        }

        self.cur.execute(
            """
            INSERT INTO signals (
                company_id,
                ai_signal,
                cloud_signal,
                growth_signal,
                innovation_signal,
                hiring_signal,
                signal_metadata,
                calculated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
            ON CONFLICT (company_id)
            DO UPDATE SET
                ai_signal = EXCLUDED.ai_signal,
                cloud_signal = EXCLUDED.cloud_signal,
                growth_signal = EXCLUDED.growth_signal,
                innovation_signal = EXCLUDED.innovation_signal,
                hiring_signal = EXCLUDED.hiring_signal,
                signal_metadata = EXCLUDED.signal_metadata,
                calculated_at = NOW()
            """,
            (
                company_id,
                buckets["ai"],
                buckets["cloud"],
                buckets["growth"],
                buckets["innovation"],
                buckets["hiring"],
                Json(metadata),
            ),
        )
        self.conn.commit()

    def get_company_signal_output(self, company_id: str):
        """Read company signal payload — for ranking integration or JSON export."""
        self.cur.execute(
            """
            SELECT
                ai_signal, cloud_signal, growth_signal,
                innovation_signal, hiring_signal,
                signal_metadata, calculated_at
            FROM signals
            WHERE company_id = %s
            """,
            (company_id,),
        )
        row = self.cur.fetchone()
        if not row:
            return None

        meta = row[5] or {}
        if isinstance(meta, str):
            meta = json.loads(meta)

        return {
            "company_id": company_id,
            "company_score": meta.get("company_score", 0),
            "news_signal_score": meta.get("news_signal_score", 0),
            "ai_signal": float(row[0] or 0),
            "cloud_signal": float(row[1] or 0),
            "growth_signal": float(row[2] or 0),
            "innovation_signal": float(row[3] or 0),
            "hiring_signal": float(row[4] or 0),
            "signal_scores": meta.get("signal_scores", {}),
            "top_evidence": meta.get("top_evidence", []),
            "article_count": meta.get("article_count", 0),
            "calculated_at": row[6].isoformat() if row[6] else None,
        }

    def export_company_json(self, company_id: str) -> str:
        return json.dumps(self.get_company_signal_output(company_id), indent=2, default=str)

    # ------------------------------------------------------------------
    # RUN LOG
    # ------------------------------------------------------------------

    def start_extraction_run(self, pipeline_version: str | None = None) -> int:
        self.cur.execute(
            """
            INSERT INTO signal_extraction_runs (pipeline_version, status)
            VALUES (%s, 'running')
            RETURNING run_id
            """,
            (pipeline_version or PIPELINE_VERSION,),
        )
        run_id = self.cur.fetchone()[0]
        self.conn.commit()
        return run_id

    def finish_extraction_run(
        self,
        run_id: int,
        status: str,
        articles_processed: int,
        sentences_written: int,
        signals_written: int,
        error_message: str | None = None,
    ):
        self.cur.execute(
            """
            UPDATE signal_extraction_runs
            SET finished_at = NOW(),
                status = %s,
                articles_processed = %s,
                sentences_written = %s,
                signals_written = %s,
                error_message = %s
            WHERE run_id = %s
            """,
            (status, articles_processed, sentences_written, signals_written, error_message, run_id),
        )
        self.conn.commit()

    def close(self):
        self.cur.close()
        self.conn.close()

    @staticmethod
    def _row_to_article(row) -> Article:
        return Article(
            article_id=str(row[0]),
            company_id=str(row[1]),
            title=row[2] or "",
            text=row[3] or "",
            semantic=row[4] or "",
            product=row[5] or "",
            source=row[6] or "",
            publication_date=str(row[7]) if row[7] else "",
        )
