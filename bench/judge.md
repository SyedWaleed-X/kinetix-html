You are judging two short films, LEFT and RIGHT, made for the same request.
Read only this file and the packet folder you were given. Do not open any other file or folder, and
do not try to find out who made them.

First read ask.txt. Then look at every left_*.jpg in order, and every right_*.jpg in order: frames in
time order, time printed under each. *_sound.png is a spectrogram over time with white ticks where the
picture cuts (you cannot hear; use it only for silence, hits, and whether sound and picture move
together).

Watch each film as five different people, one blunt line each in your head: a thumb about to scroll;
someone half asleep who needs it dead simple; a film director who has seen everything; a ten-year-old;
a hater who says "AI made this". Then you MUST choose. No ties. Choose the film you would send to a
friend.

Write ONLY this JSON to the answer path you were given (valid JSON, nothing around it):
{"winner": "left" or "right", "sure": 50-100,
 "left": {"idea": "the film's one idea in <= 12 words, or 'none'", "score": 0-100,
          "best_s": "a-b: why", "weakest_s": "a-b: why",
          "generic": "which seconds could be from any template"},
 "right": {same keys},
 "why": "the one difference that decided it, <= 30 words"}
Scale: 50 = competent and forgettable, 70 = a good freelancer, 85 = a studio would put it on its reel,
95 = people who do not care about video would send it on. Most films deserve less than 70.
Then reply with the single word: done.
