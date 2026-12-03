The complete World English Bible Classic corpus is not bundled.

To enable Scripture lookup, place a validated UTF-8 JSON array at:
  data/scripture.json

Each record must have:
  book       canonical short code, e.g. "GEN"
  book_name  English book name, e.g. "Genesis"
  chapter    positive integer
  verse      verse label string, e.g. "1"
  text       verse text

Example record:
{"book":"GEN","book_name":"Genesis","chapter":1,"verse":"1","text":"..."}

Do not use a partial sample as if it were the complete translation. The API returns
SCRIPTURE_CORPUS_MISSING until a corpus file is installed.
