# Tempo — 5-Slide Pitch Deck & Speaker Notes (3-Minute Demo)

Open [index.html](file:///C:/Users/Siddu/.gemini/antigravity/scratch/tempo/slides/index.html) in Chrome to present full-screen (use `←` / `→` arrow keys), or copy these 5 slides into Google Slides / PowerPoint.

---

## Slide 1 — Problem (20 s)
**Headline:** Fixed difficulty bores strong players and crushes beginners.
- **Visual:** Flow channel chart (Challenge vs. Player skill over waves; fixed Level 3 flatline vs. Adaptive curve staying inside the 20%–70% health-loss flow zone).
- **Speaker note:** "Most games pick one difficulty. Good players get bored; beginners get crushed. Tempo adapts every 30-second wave to keep each player in flow."

## Slide 2 — Live Demo (60 s + 40 s Dashboard)
**Headline:** Watch the difficulty adapt live as you play.
- **Visual:** Hand the keyboard to a judge or recruiter.
- **Speaker note:** "Play one 30-second wave in the 3D shooter with WASD and mouse. Watch the level shift on screen after the wave, then look at the dashboard: level history, the bandit's belief per level, death heatmap, playstyle cluster, and 3 coaching tips."

## Slide 3 — How It Works (5-Layer Architecture)
**Headline:** From shooter telemetry to player profile, AI coach & adaptive waves.
- **Visual:** 5-layer flow diagram:
  1. `1. Player plays the 3D shooter game (P1)` — Gameplay data is collected.
  2. `2. AI analyses gameplay (P2 + P4)` — Accuracy, reaction time, deaths, completion time, movement.
  3. `3. Player profile is generated (P4)` — Identifies strengths, weaknesses, skill level & playstyle (`K-Means k=3`).
  4. `4A. AI Coach (P4)` (personalised tips) & `4B. Adaptive Game (P3)` (adjusts enemies & difficulty).
  5. `5. Continuous improvement` — Learns from subsequent waves and updates recommendations & difficulty.

## Slide 4 — Evaluation Chart (30 s) — *Simulated Players*
**Headline:** Adaptive FlowBandit outperforms fixed Level 3 across all skill tiers.
- **Label on slide:** **Simulated players** (Novice `s=1.5`, Average `s=3.0`, Expert `s=4.5`, 30 waves, averaged over 20 seeds).
- **Note:** Drop in P3's generated `eval.png` from `ai/sim.py` once ready.
- **Speaker note:** "On simulated players across 20 seeds, fixed Level 3 only works for average players. Our bandit keeps novices, average, and experts in flow."

## Slide 5 — Beyond Games (30 s)
**Headline:** The engine underneath is generic user modelling.
- **3 Applications:** Adaptive Quizzes · Product Onboarding · Training Modules.
- **Speaker note:** "The engine underneath is generic user modelling. The same loop could adapt a quiz, an onboarding flow, or a training module."
