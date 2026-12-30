# TikTok videos

Short, vertical (1080×1920, 31 s) scam-awareness videos built from the bot's own data.
They have **no sound**: add a sound or a voiceover inside TikTok before posting.

| # | Video | Data used |
|---|---|---|
| 01 | `01_scam_scanner.mp4`: "170 of 342 new meme coins died in 24 hours" + 4 red flags | Launch strategy, 24h results |
| 02 | `02_hype_grades.mp4`: "My bot's highest-rated coins did the worst" | Launch 24h average by grade |

Posting rules: no coin addresses, prices, buy buttons, wallet balances or "buy / profit / 100x";
always "Education only · Not financial advice".

## Re-render a video (needs Node + Playwright + ffmpeg)

Each video is one HTML page with a `render(t)` function. `render.js` screenshots it 30 times
a second; ffmpeg joins the frames:

```bash
mkdir frames
node render.js 02_hype_grades.html frames
ffmpeg -framerate 30 -i frames/f%04d.jpg -f lavfi -i anullsrc=r=44100:cl=stereo -shortest \
  -c:v libx264 -pix_fmt yuv420p -crf 18 -c:a aac -movflags +faststart out.mp4
```
