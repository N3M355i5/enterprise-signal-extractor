from database.postgres import PostgresDB
from preprocessing.sentence_splitter import SentenceSplitter

db = PostgresDB()
splitter = SentenceSplitter()

article = db.get_articles(limit=2)[1]

print(article.title)
print()

sentences = splitter.split(article)

for i, sentence in enumerate(sentences, start=1):
    print(f"{i}. {sentence}")

db.close()