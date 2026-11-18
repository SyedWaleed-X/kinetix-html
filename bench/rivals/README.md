# bench/rivals

One composition rendered by KinetixHTML, HyperFrames and Remotion (see `BENCHMARKS.md`).

- `make.py` writes the three projects from one spec; `run.py` times and verifies them.
- `remotion/`, `hyperframes/`: pinned `package.json` + lockfile (committed); `node_modules`
  and renders are not.
- `media/clip60.mp4` (not committed, *.mp4 is ignored): 60 s of the 20-minute bench source
  with a 12-bit frame counter burned into the top-left 576x48 pixels, made with:

```
ffmpeg -ss 300 -t 60 -i bench/media/long/long20.mp4 -an -filter_complex "[0:v]format=yuv420p,geq=lum='if(lt(Y,48)*lt(X,576), 255*mod(floor(N/pow(2,floor(X/48))),2), lum(X,Y))':cb='if(lt(Y,48)*lt(X,576),128,cb(X,Y))':cr='if(lt(Y,48)*lt(X,576),128,cr(X,Y))'" -c:v libx264 -preset veryfast -crf 18 -g 30 -pix_fmt yuv420p bench/rivals/media/clip60.mp4
```

Bit i of the frame number is the 48x48 block at x = 48 i (white = 1). `run.py` reads it
back from every output frame to prove each tool shows the right source frame.
