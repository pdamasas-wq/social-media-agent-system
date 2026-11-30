# CELSIUM website audit (2026-11-30)

Source: live fetch of https://celsiumwellness.com: home, Our Story, Bespoke Solutions, Design & Build,
Client Projects, Products, Saunas, Jonas, Tauras, Tubs, Longevity, Glamping Pods, Partner/Trade Access,
Quality Policy, Blog, Contact. The findings below were turned into `config/brand.yaml` (protected).

## Positioning (as stated on the site)
- Title: *"Scandinavian Premium Saunas & Bespoke Wellness"*. Hero: *"The Ritual Your Day Deserves"* /
  *"Luxury Scandinavian Saunas & Bespoke Wellness Architecture"*.
- Manufacturer, not reseller: *"we are more than just a sauna provider – we are the manufacturer"*;
  everything built in-house in **Šiauliai, Lithuania**; *"Crafted since 1994"*; a family *"working in
  manufacturing for 32 years together"*.
- Private homes **and** hospitality. Delivery to *"Europe, the UK, the US and Australia"*. Bespoke
  projects take *"from 6 weeks, order to installation"* and are installed *"by our own installation team, not a subcontractor"*.

## Products (names exactly as on the site)
- **Thermal saunas** (insulated timber frame, all-season): Jonas (Mini, Classic, Grand, Classic Lounge,
  Grand Lounge), Else, Tauras.
- **Craft saunas** (44 mm interlocking solid timber logs): Ula, Joris, Herkus, Jonas Modular, Tauras Modular.
- **Signature Collection:** Arc (arched aluminium windows).
- Hot tubs: Benas, Lukas, Aquavia. Aquavia swim spas. Aiste ice baths. Alpha infrared loungers. Outdoor
  showers, glamping pods, accessories, red light therapy panels (Longevity).
- Materials: exterior Thermo Pine, Thermo Radiata Pine, Thermo Ash, Yakisugi / Shou Sugi Ban;
  interior Aspen, Thermo Aspen, Black Alder.

## Proof points (verified on the site → `verified_claims`)
BIG SEE Product Design Award 2026 (Tauras). Dezeen Showroom feature (Jonas, Jan 2026). ArchDaily catalogue
listing. 5-year structural warranty on Thermal saunas, 2 years on everything else. Trade Access for
architects, designers and dealers (trade pricing, CAD/3D files, white-glove EU/UK/US delivery). Ten
published client projects (Monte Styria AT, Haidershofen AT, West Yorkshire UK, Marbella ES, near Munich
DE, Algarve PT, Netherlands rooftop, Willingen DE design hotel, Wuppertal DE, Weißenhorn DE).

## Tone of voice observed
- Calm, warm and craft-focused. No emojis, no discount language. Prices shown plainly ("Starting at €13 750").
- Repeated phrases: *elevate*, *everyday rituals*, *thoughtfully designed*. Social copy should vary its
  vocabulary, so these are flagged as soft warnings.
- The bespoke and blog pages are strongest: concrete, specific, honest ("an honest answer", "how it
  actually works"). That is the register the Copywriter targets.

## Visual identity (from site CSS)
Typeface **Manrope**. Deep burgundy `#5E0F17` / `#800116` / `#741A22`, near-black `#14110F`, charcoal
`#2B2B2B`, warm neutrals stone `#E3DDD4`, sand `#DBC9B9`, taupe `#C9B8A8`. Photography: real installations,
natural light, architecture first.

## Social profiles linked from the site
Instagram [@celsium.wellness](https://www.instagram.com/celsium.wellness/) ·
Facebook [Celsiumwellness](https://www.facebook.com/Celsiumwellness/) ·
LinkedIn [celsium-wellness](https://www.linkedin.com/company/celsium-wellness/) ·
Pinterest [CelsiumWellness](https://www.pinterest.com/CelsiumWellness/) ·
TikTok [@celsiumwellness](https://www.tiktok.com/@celsiumwellness) ·
YouTube [@CelsiumWellness](https://www.youtube.com/@CelsiumWellness). Regional sites: celsium.com.au, celsiumwellness.es.

## Risks found (and the rule that guards each)
| Finding | Rule |
|---|---|
| Quality Policy says the QMS is *"based upon the requirements of ISO9001:2015"*. No certificate is shown. | "ISO certified" is **blocked**; the allowed wording is in the claims registry |
| Longevity / red light therapy pages invite health-outcome language | Health-outcome claims (heal, detox, immunity, anti-aging…) are **blocked** |
| Client Projects page: the card titled "Jonas Classic Shou Sugi Ban Sauna" shows the Else Classic Weißenhorn description | Content-team fix recommended. Agents only reference projects from the registry. |
| Superlatives would be unverifiable | Superlatives produce a warning |
| Site vocabulary repetition | Overused-vocabulary warning |

## Recommended content pillars (→ `config/strategy.yaml`, change requires approval)
Architecture & Design 22% · Client Projects 22% · Craftsmanship & Making 16% · Trade/Professionals 14% ·
Ritual & Wellness 10% · Practical Expertise 10% · Recognition & Press 6%.
