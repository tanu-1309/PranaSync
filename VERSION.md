# PranaSync version 2

A copy of version 1 (26 November 2026) with one addition. Version 1 is unchanged: `../PranaSync_AI/exports/PranaSync_v1.zip` and the `PranaSync_AI` folder.

## New in version 2

Home, after sign-in, has **Your body at a glance** (`web/js/body.js`, `web/js/body3d.js`, `web/css/body.css`): a **rotatable 3D body with real human anatomy** in plain WebGL (skin, heart, lungs, liver, pancreas, kidneys, brain, arteries, veins, pelvis and reproductive organs from HuBMAP's reference objects; a reference body of the person's sex, not their own; pulses along the vessels, breathing lungs; drag, zoom, colour by status; a 2D drawing where WebGL is missing), with a beating heart (at the person's recorded resting rate) and the blood's loop, 12 parts of the body with their readings, a short summary, the scores (readings in usual range and the three risk classes with evidence) and "About you". The drawing groups readings by body part; it is not a scan and not a diagnosis. The animation can be paused and stops for people who ask for reduced motion.

## Anatomy models: credit and rebuild

HuBMAP CCF 3D Reference Object Library v1.2 (https://github.com/hubmapconsortium/ccf-releases/tree/main/v1.2/models), **CC BY 4.0**: Browne, K., Schlehlein, H., Herr II, B. W., Quardokus, E., Bueckle, A., Börner, K. (2022). HuBMAP CCF 3D Reference Object Library. Made from Visible Human data; the brain is from the Allen Human Reference Atlas. Changes made: simplified (vertex clustering), vessels split into arteries and veins by name. **Keep this credit wherever the figure is shown**, including slides.

The downloaded files (24 `.glb`, about 104 MB) are in `../hubmap_download` and are not needed to run the portal. To rebuild `web/models/`: `python -I scripts/build_body_models.py ../hubmap_download`.

No thyroid, full skeleton or muscle models exist in that library, so those parts show a marker only.

## Run it

```powershell
$env:PYTHONPATH = "src"; python scripts/serve.py --port 8030
```

This copy has its own `.env` and data folder, but uses the **same PostgreSQL database** as version 1 (same `DATABASE_URL`), so sign-ins and records are shared. Uploads made in one version store their files and sealed copies in that version's folder only.

This folder is not a git repository.
