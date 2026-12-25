---
id: Y252
date: 2026-12-24
title: "A run started with `nohup` goes on when its terminal closes (amends Y238 (1), \"It never goes on in the…"
---

**A run started with `nohup` goes on when its terminal closes (amends Y238 (1), "It never goes on in the background").** Whoever types `nohup` asks for exactly that, and it is what `nohup` does for every other program (POSIX: the hang-up signal is ignored). Without `nohup` a closed terminal still stops the run, also one started with `&`. Known cost: such a run can go on with an output on and nobody at the terminal. What helps (owner, 2026-12-24): the website, where its questions can be answered today and where **Stop** comes with Y238 (5), and `testerkit attach` (roadmap), which picks it up in a new terminal. Not chosen: stop it anyway. Built with Y238. Owner ruled A.
