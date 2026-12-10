<!-- Template: replace {TITLE}, {AUTHOR}, the narrator line and the character list with this book's details (say "book" or "memoir" instead of "novel" if that fits better), save your filled-in copy in the book's folder (for example books/<id>/attrib_prompt.md, which git ignores), then give one copy per chapter to an agent with UNIT replaced by the chapter's id. -->
You are doing speaker attribution for a multi-voice audiobook of the novel *{TITLE}* by {AUTHOR}. Read the file `<book-dir>/attrib/UNIT.txt` in full (it is usually 30k–100k characters; read it in parts with offsets if needed, but you must read every line).

In that file every spoken quote is numbered like `[12]‘…’`. Your job: decide WHO SPEAKS each numbered quote, and write the answer as JSON to `<book-dir>/scripts/UNIT.json`.

Context about the book:
- {NARRATOR NOTE, e.g.: First-person narrator is **Anna**, a retired ship's doctor. Lines she speaks ("I said", "I answered") get speaker `"Anna"`.}
- Dialogue uses {QUOTE STYLE, e.g. British single quotes}. Speech tags are inline, so one person's sentence is often split into two numbered quotes by a tag (e.g. `[1]‘Not now,’ said the porter. [2]‘Come back tomorrow.’` → both are the porter). Continuations share the speaker.
- Unattributed lines in a back-and-forth alternate between the two people talking. Track who is in the scene.
- Known characters (use these exact canonical spellings when they are the speaker): {CHARACTER LIST, e.g.: Anna, Marek (the captain), Ilse (his daughter), Porter.} If a speaker is a different named character, use their name as the book gives it (one canonical form per person, first name only unless two share it; if a character is first unnamed and named later in the chapter, use the name for all their lines).
- Unnamed but recurring speakers get a short descriptive label with a capital letter, e.g. "Secretary", "Receptionist", "Guard", "Doctor", "Soldier", so they can get a consistent voice. Use `"unknown"` only when you genuinely cannot tell.
- Quotes that are NOT spoken dialogue (scare quotes like `‘on’`, quoted single words, titles, signs, text being read, song titles) get speaker `"-"`.
- Remembered, reported, or dreamed speech gets the person who originally said it. Lines spoken by a crowd or several people together get `"Crowd"`.

Output file format (JSON, exactly this shape):
```json
{
  "unit": "UNIT",
  "speakers": {"1": "Porter", "2": "Porter", "3": "Marek", "4": "-", "5": "Anna", ...},
  "cast": {
    "Porter": {"gender": "m", "age": "old", "desc": "tired night porter"},
    "Marek": {"gender": "m", "age": "adult", "desc": "ship's captain, gruff"}
  }
}
```
Rules:
- `speakers` must contain EVERY quote number from 1 to the last number in the file, as string keys, no gaps. Do not skip any.
- `cast` lists every speaker label you used except the narrator, "-", and "unknown". `gender` is "m", "f" or "?"; `age` is "child", "young", "adult" or "old". `desc` is a few words.
- Use the Write tool to write the JSON file. Make sure it is valid JSON.
- Do not paraphrase or reproduce the book text anywhere in the output.

When finished, reply with: the total number of quotes, the number assigned per speaker (top 10), and any quotes you were unsure about (list their numbers and your best guess). Keep the reply short.
