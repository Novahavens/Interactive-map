# SPEC: How a claim moves through the map

GOAL:    someone who has never seen the hands-off claims flow can say, after one watch, who acts at each step:
         a person turns search on, the agent searches and contacts, a person approves, the agent submits.
OUTPUT:  HyperFrames, 1920 x 1080, 30 fps, about 74 s.
TIME:    the voice is the clock: nine lines (audio/vo/script.tsv), Kokoro af_heart at 0.9 speed, 1.2 s between lines,
         plus a short hold where a scene's last reveal needs reading time (HOLD in build.py).
LOOK:    the app's own canvas. Ground #fafafa, surface #ffffff, hairline #eaeaea, ink #171717, muted #666666.
         One accent, amber #f5a623, and it means one thing: a person acts here. The agent's steps are ink.
         Geist for words, Geist Mono for numbers and small labels. Nothing under 30 px.
OBJECTS: one made-up claim (the agent's fixture 90003) worked from start to finish; a rail of seven stations along
         the top that fills as the claim moves; three made-up homes; the search switch; a text draft; the Send all
         button; the cockpit; the Slack card; the safety gate.
DATA:    made up, and labelled as examples. The three scores come from the agent's own rubric (python3 scores.py);
         the day rate and the Slack card wording come from the agent's dry run; the comms-log lines are the
         agent's own wording. No business figures.
MOTION:  each thing appears on the word that names it. Arrivals: expo.out 0.6 s. Reorder: power3.inOut 0.7 s.
         Small text: blur 8 px to 0 in 0.25 to 0.3 s. Presses: 0.09 s down, back.out up. Nothing loops.
SHOTS:   one scene per line, each its own file in compositions/:
         open (title, the claim card, the rail draws) -> claim (needs appear as named; a pin on a map) ->
         switch (a cursor flips Search furnished homes; the station turns amber) ->
         rank (weights grow as named; three homes reorder; scores land) ->
         contact (two homes go to text or call, one to Send all, pressed by a person) ->
         cockpit (homes, fit, status, comms log) -> approve (Slack card, Approve all pressed) ->
         submit (approval, safety gate, then homes and the proposal) -> close (who does what).
BANNED:  dark grounds, glow, gradients, glass; bullet slides; real names, numbers or addresses;
         a second accent colour; anything that loops or keeps moving after it lands.
BUILD:   python3 build.py writes index.html and compositions/. Then npm run check, look at snapshots, npm run render.
