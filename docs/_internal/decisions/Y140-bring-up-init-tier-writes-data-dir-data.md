---
id: Y140
date: 2026-11-23
title: "The bring-up `init` tier writes `data_dir: data`"
---

**The bring-up `init` tier writes `data_dir: data`** (amends Y85). Today only the bench tier does (`init.py:228-257`, "learning runs … don't pollute the global … store"); bring-up writes none, so a newcomer's practice runs mix into the machine-wide store. Now every `init` tier keeps first runs in `<project>/data/`; `testerkit data promote` (`cli/data_cmd.py:182`) moves them to the global store later. Plan cards L0-1 and L9-6: bring-up writes `data_dir: data`; the fresh-clone check confirms runs land in `<project>/data/`.
