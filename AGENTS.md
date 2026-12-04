# ChairGuide project guidance

These rules apply to the whole project: backend, web app, scripts, data, tests, and documentation.

## Safety and product claims

- Keep the real-time control and safety path local. Cloud services must not issue live motion commands.
- Treat learned intent and policy outputs as proposals. A deterministic safety layer must filter actions before actuation; uncertain models must be able to abstain.
- Do not describe simulation, public-dataset results, or synthetic users as clinical or real-wheelchair validation.
- State the assumptions, scenarios, and limitations behind every safety result. Do not claim formal guarantees unless they are actually proved for the stated model and assumptions.

## Privacy and data

- Do not write raw RGB, depth, EEG, ECG, or other personal signal data to logs or send it to cloud services.
- Keep data collection explicit and minimal. Document dataset source, license, preprocessing, and participant/session split for every learned model.
- Keep public-dataset feasibility results distinct from results collected from intended wheelchair users.

## Reproducibility and maintenance

- Generate reported metrics from versioned scripts and configurations; never hand-edit benchmark results.
- Seed simulation and evaluation runs, and preserve enough metadata to reproduce each result.
- Compare learned methods with the existing hand-tuned controller and report safety, user-control, uncertainty, and latency measures.
- Preserve legacy prototypes until replacement behavior and dependencies have been reviewed.
- Keep the Three.js scene as a visualization of simulator output, not part of the control or safety path.
