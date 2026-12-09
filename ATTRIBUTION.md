# Attribution

**Zenkai** is an India-focused adaptation of **Florence**, an elder-care navigation agent created by
**Morrison Chang, Douglas MacKrell and Andrew Lai**
([github.com/DouglasMacKrell/florence](https://github.com/DouglasMacKrell/florence)).

The original conversation engine, state machine, matching approach, security design and test suite
come from the original project. Zenkai does not claim authorship of those inherited components.

## What Zenkai changes

- Rebrand (name, UI, prompts, saffron palette, favicon) and a new homepage
- India localization: ₹ with lakh/crore grouping and rupee-amount parsing (`40k`, `1.5 lakh`),
  6-digit PIN codes, +91 mobile numbers, kilometres, 112 / 108 emergency numbers
- Synthetic Maharashtra-centred provider catalog (`data/providers.json`, all fictional)
- Kothrud, Pune demo scenario, updated tests, and Netlify/Render/Neon/Groq deployment configuration

## Licence status — action needed before publishing

The upstream repository ships **no LICENSE file**, so all rights are reserved by its authors by
default. Before making Zenkai public or presenting it beyond your own coursework, ask the Florence
authors for written permission (or confirm a licence), and keep this file and the in-app credit
line in place.
