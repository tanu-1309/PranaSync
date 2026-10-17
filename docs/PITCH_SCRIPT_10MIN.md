# Pitch script: 10 minutes, 10 slides

For `docs/PranaSync_Pitch_Deck.pptx` (the current deck). It replaces `PRESENTATION_SCRIPT_10MIN.md` and `PRESENTATION_TEAM_SPLIT.md`, which describe the older Week 9 client deck. Timings add up to 10 minutes; the live demo runs after slide 10 for about 3 minutes.

| Slide | Title | Who speaks | Minutes |
|---|---|---|---|
| 1 | A health record that explains itself, | Tanusree | 0.5 |
| 2 | People hold health numbers they cannot read | Tanusree | 1 |
| 3 | Upload anything. Understand it in seconds. | Sneha | 1 |
| 4 | This is what Ravi sees after three documents | Tanusree | 1.5 |
| 5 | Nothing is trusted until the person has checked it | Uday | 1 |
| 6 | Measured, not claimed | Sindhu | 1.5 |
| 7 | One record. Two readers. | Tanusree | 1 |
| 8 | How it works, in one picture | Uday | 1 |
| 9 | What we have not claimed, and what is next | Sindhu | 1 |
| 10 | Now the live demo: a photo of a lab report, three classes, what is missing, and what changed two months later. | Tanusree | 0.5 |

## What to say, slide by slide

### Slide 1: A health record that explains itself, (Tanusree, 0.5 min)

Open with the person, not the product: 'Ravi, 58, has three lab reports and a phone full of photos. He cannot tell what they say about him.' Then the line on the slide. 20 seconds.

### Slide 2: People hold health numbers they cannot read (Tanusree, 1 min)

Three problems, one sentence each. End on the third: it is the one competitors will not admit.

### Slide 3: Upload anything. Understand it in seconds. (Sneha, 1 min)

Walk the five boxes left to right. Stress 'a photo works' and 'you check every value'.

### Slide 4: This is what Ravi sees after three documents (Tanusree, 1.5 min)

Switch to the live demo here if time allows. Point at: the class, the reasons, the evidence bar, 'nothing important is missing'.

### Slide 5: Nothing is trusted until the person has checked it (Uday, 1 min)

This is the screen judges remember. Say: 'We never silently trust a machine reading.'

### Slide 6: Measured, not claimed (Sindhu, 1.5 min)

Read the three big numbers aloud. Then the caveat out loud: practice data. Judges trust the team that states its own limits.

### Slide 7: One record. Two readers. (Tanusree, 1 min)

Show the Home screen, then press 'Open the clinical view'. 20 seconds.

### Slide 8: How it works, in one picture (Uday, 1 min)

Keep to one sentence: 'Code does the numbers, models place and explain, nothing diagnoses.'

### Slide 9: What we have not claimed, and what is next (Sindhu, 1 min)

End the substance on honesty. Then the close.

### Slide 10: Now the live demo: a photo of a lab report, three classes, what is missing, and what changed two months later. (Tanusree, 0.5 min)

Hand over to the demo. Have the photo, A1 and A4 ready (sample_documents). If the network fails, play the 90-second backup video.

## Demo order (3 minutes)

1. Sign in as the sample record. Home: the ring, 'what would help', the plain headline.
2. Upload `A1_Ravi_lab_report...pdf`. Review page: the original beside the values; correct one value; Save.
3. Upload `H1_PCOS_hormone_panel...pdf` (as PC0001): testosterone and LH/FSH move from 'What would help' to 'Now provided by your documents'. Say aloud that extra labs do not change the three classes.
4. Open the clinical view. Show the statistics tab.
5. How it works, Architecture: point at the sealed store and the safety checks.

Have a 90-second backup video ready if the network fails. If the hosted AI is rate-limited, Home shows a plain headline and 'Try again': say so, it is the honest state.

## Questions to expect

See `docs/PITCH_QA.md`. The three hardest: 'Is the model validated?' (no: practice data, development check only, no clinician review yet), 'Why not just use a big model?' (the reasons and the safety checks are ours, the model only words them), 'Is it fine-tuned?' (the kit is ready, it needs a GPU, say so).
