## 6. The loop (four or five tool calls from here to a first export; tools take seconds, your turns take minutes)
1. **One turn:** write `EDIT_PLAN.md` (under 60 lines): the five banned films, the idea in one
   sentence, the turn and its second, then the table `| s | see | hear |` with a row for every second
   or run (`| 4-6 |`); a chosen stillness starts with `hold:`. In the SAME turn send every media call
   (gather, depth, voice, captions): independent calls go out together.
2. **Write the whole `edit.html` with your file-writing tool** (a shell heredoc over 30 KB is
   refused and you pay for it twice). Put numbers you will tune in named constants at the top.
3. **Look at the turn first**, the riskiest second: `kinetix render-frames <edit> "a-b:step"`. If the
   idea does not land in stills, change the idea's staging now, not the polish.
4. **`kinetix review <edit>`** exports `out.mp4` and judges the file itself: every second, sync, type,
   loudness. Read its pictures as five people: a thumb about to scroll, someone half asleep, a
   director who has seen it all, a ten-year-old, a hater who says "AI made this".
5. **Name the three weakest seconds, always three, however good it is.** For each: could another
   prompt or a template have made this second? Then it gets a new idea, not more polish. Rebuild all
   three in one edit, review again. Do this twice, then stop and deliver `out.mp4`.
A finding from `review` is a fact about the file, not an order: fix what a viewer would notice, and say
in the plan why you keep the rest. Deliver: the path, the idea in one sentence, what is weak.
