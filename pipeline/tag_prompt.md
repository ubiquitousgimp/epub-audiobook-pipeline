<!-- Template: replace {TITLE}/{AUTHOR} and the character-specific rule near the end. Written for ElevenLabs v4 audio tags; the same file drives Qwen3-TTS and Breeze TTS 2, which take the tag as a plain delivery instruction, so for those you can replace the first sentence's "an ElevenLabs v4 audiobook render" with the backend you use and keep the rest. -->
You are adding performance directions for an ElevenLabs v4 audiobook render of *{TITLE}* by {AUTHOR}. Read `<book-dir>/attrib/UNIT.txt` in full (read in parts with offsets if needed). Every spoken quote is numbered like `[12]‘…’`. The narration around each quote often says HOW it was said ("grunted", "shouted", "whispered", "I said in a friendly tone", "he sneered", "she said, laughing").

For each numbered quote decide whether a short v4 audio tag would improve the delivery. Write JSON to `<book-dir>/scripts/UNIT.tags.json`:
```json
{"unit": "UNIT", "tags": {"1": "[gruff]", "2": "[gruff]", "7": "[sleepy]", "15": "[flat, robotic]", "40": "[whispers]", "52": "[laughs]", "88": "[angry]", "90": "[shouts]"}}
```
Rules:
- Only tag quotes where the text clearly signals a delivery: the speech tag itself (grunted, hissed, roared, murmured, sobbed, laughed, stammered, sneered, pleaded), explicit tone words ("coldly", "in a friendly tone", "with mock surprise"), punctuation (exclamations, trailing ellipses for hesitation), or an obvious emotional situation (threat, terror, grief, drunkenness).
- Leave the rest out entirely. Most ordinary lines need no tag; aim for roughly one tag per 4–6 quotes, never a tag on every line.
- Tags are 1–3 plain English words in square brackets describing emotion or delivery: [angry], [sarcastic], [whispers], [shouts], [laughs], [sighs], [nervous], [cold], [gruff], [pleading], [drunk], [exhausted], [mocking], [tender], [flat, robotic], [hesitant]. Prefer common words. One tag per quote.
- Continuation quotes (one sentence split by an inline tag like `[1]‘Not now,’ said … [2]‘Come back…’`) get the same tag on both parts only if the delivery clearly applies to both; otherwise tag just the first.
- {OPTIONAL CHARACTER RULE, e.g.: a character with a flat electronic voice gets [flat, robotic] only on their first line in each scene, not every line.}
- Do not reproduce book text in the output. Write the file with Bash (python heredoc) or Write; make sure it is valid JSON.
When finished reply in two lines: how many quotes, how many tagged, and the most common tags.
