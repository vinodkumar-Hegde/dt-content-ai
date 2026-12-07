# Checkpoint: before the 3D Anatomy Atlas upgrade (2026-12-04)

Contents
- code-and-assets.tgz : brain/ (server), web/ (student app, admin, 3D models), tools/, config, memory/kb3d/ (single STL models)
- brain.db            : full copy of memory/brain.db taken with sqlite's online backup

To roll back
1. Stop the app server.
2. From the project folder:  tar -xzf work/checkpoints/2026-12-04-pre-3d-atlas/code-and-assets.tgz
3. Only if the database must go back too:  cp work/checkpoints/2026-12-04-pre-3d-atlas/brain.db memory/brain.db
   (this also undoes everything learned or verified after the checkpoint)
4. Start the app again.
