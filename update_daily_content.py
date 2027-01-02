import json,re,requests,os
from datetime import date
from pathlib import Path
from bs4 import BeautifulSoup
ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/"data"; DATA.mkdir(exist_ok=True)
H={"User-Agent":"Catholic-Prayers-GitHub-Action/1.0"}
def html_page(url):
 r=requests.get(url,headers=H,timeout=30); r.raise_for_status()
 return r.text
def html_text(url): return BeautifulSoup(html_page(url),"html.parser").get_text(" ",strip=True)
def clean(s): return re.sub(r"\s+"," ",s or "").strip()
def parse_verse_of_day(page,expected_date=None):
 soup=BeautifulSoup(page,"html.parser")
 ref_re=re.compile(r"((?:[1-3]\s+)?[A-Za-z]+(?:\s+[A-Za-z]+)*)\s+(\d+:\d+(?:-\d+)?)")
 for date_tag in soup.find_all("time",attrs={"datetime":True}):
  ds=date_tag["datetime"][:10]
  try:
   date.fromisoformat(ds)
  except ValueError:
   continue
  if expected_date and ds!=expected_date: continue
  section=date_tag.find_parent("section")
  if section is None: continue
  paragraphs=section.find_all("p")
  for index,p in enumerate(paragraphs[:-1]):
   rm=ref_re.fullmatch(clean(p.get_text(" ",strip=True)))
   if not rm: continue
   vtext=clean(paragraphs[index+1].get_text(" ",strip=True))
   link=section.find("a",href=re.compile(r"/bible/"))
   tm=re.search(r"\.([A-Z0-9]+)(?:[?#].*)?$",link["href"]) if link else None
   if vtext and tm:
    return ds,f"{clean(rm.group(1))} {rm.group(2)}",tm.group(1),vtext
 if expected_date:
  raise RuntimeError(f"Bible.com page does not contain today's Verse of the Day: {expected_date}")
 raise RuntimeError("Could not find a dated Verse of the Day on Bible.com")

# Bible.com may still publish the previous local day's verse shortly after
# midnight UTC. Use its published date unless a date was explicitly requested.
requested_date=os.getenv("CONTENT_DATE")
if requested_date: date.fromisoformat(requested_date)
bu="https://www.bible.com/verse-of-the-day"
ds,ref2,translation,vtext=parse_verse_of_day(html_page(bu),requested_date)
d=date.fromisoformat(ds)

# 1) Vatican News supplies the official liturgical Gospel reference for the date.
vu=f"https://www.vaticannews.va/en/word-of-the-day/{d.year}/{d.month:02d}/{d.day:02d}.html"
s=html_text(vu)
m=re.search(r"Gospel of the day\s+From the Gospel according to\s+([A-Za-z]+)\s+([0-9]+:[0-9,\-]+)",s,re.I)
if not m: raise RuntimeError("Could not find the Gospel reference on Vatican News")
book, chapter_verses=m.group(1),m.group(2).rstrip(",")
ref=f"{book} {chapter_verses.rstrip(',')}"

# 2) Fetch the complete reading in the public-domain King James Version.
# This avoids copying the copyrighted lectionary wording from Vatican News.
api_book={"Matthew":"Matthew","Mark":"Mark","Luke":"Luke","John":"John"}.get(book,book)
api_url=f"https://bible-api.com/{requests.utils.quote(api_book+' '+chapter_verses,safe='') }?translation=kjv"
r=requests.get(api_url,headers=H,timeout=30); r.raise_for_status(); bj=r.json()
gtext=clean(bj.get("text",""))
if not gtext: raise RuntimeError("Bible API returned no Gospel text")
(DATA/"daily-gospel.json").write_text(json.dumps({
 "date":ds,"title":"Daily Gospel","reference":ref,"translation":"KJV",
 "text":gtext,"source":vu,
 "text_source":"https://bible-api.com/","text_source_note":"Complete Gospel displayed in the public-domain King James Version. Vatican News is the liturgical source for the day's Gospel reference."
},ensure_ascii=False,indent=2),encoding="utf-8")

# 2) Bible.com Verse of the Day
(DATA/"daily-verse.json").write_text(json.dumps({"date":ds,"title":"Verse of the Day","reference":ref2,"translation":translation,"text":vtext,"source":bu},ensure_ascii=False,indent=2),encoding="utf-8")
print("Updated",ds,ref,ref2)
