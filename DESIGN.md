# MENVI Fashions Design System

<!-- Status: implemented from the current Django storefront and verified responsive flows. -->

## Design intent

Premium men's streetwear with an editorial, minimal voice. Product photography and the garment itself lead; navigation, filters and ordering controls stay quiet and easy to use. The system follows MENVI's supplied brand brief. A photography-first retail reference informed the image-led merchandising and flat product presentation, while MENVI's own colors, type and copy remain authoritative.

## Brand palette

| Token | Value | Use |
|---|---|---|
| `--accent-black` | `#0B0B0B` | Main navigation, dark actions, strong text |
| `--accent-ochre` | `#C8A96A` | Brand accent, selected details, restrained emphasis |
| `--bg-sand` | `#F5F1E8` | Main page background |
| `--text-primary` | `#242424` | Primary text |
| `--bg-bone` / `--text-inverse` | `#FFFFFF` | Clear surfaces and text on dark surfaces |
| `--bg-stone` | `#EEEAE1` | Secondary warm surface |
| `--text-secondary` | `#595959` | Supporting text |
| `--border-hairline` | `#E3DCCF` | Subtle dividers |

Semantic green, amber and red tokens are reserved for availability, validation and order status. They do not replace the brand palette in promotional UI.

## Typography

- Manrope is self-hosted and used for body copy, navigation, forms and most headings.
- Cormorant Garamond is self-hosted for selected editorial accents.
- Use the local `@font-face` files and keep `font-display: swap`; do not add external font requests.
- Keep product names and checkout labels easy to scan. Use uppercase sparingly for short utility labels.

## Layout and components

- Main content is centered to `--max-width: 1480px`, with fluid side gutters `clamp(20px, 4.5vw, 64px)`.
- Product listings use portrait media with a consistent 3:4 image frame. Product cards stay flat, with the product image carrying visual weight.
- Product detail pages put the gallery beside size, price, stock and purchase controls on desktop, then stack them on mobile.
- Checkout keeps delivery details and an itemized order summary together; the summary stacks below the form on narrow screens.
- Use hairline borders and square or lightly rounded surfaces. Avoid decorative elevation and additional brand colors.
- Primary actions use black or champagne gold with clear hover, focus, disabled and error states.

## Responsive behavior

The current CSS adapts at 1024, 900, 768, 760, 700, 640 and 360 pixels. Desktop merchandising uses a category rail beside four product cards. On phones, categories become a horizontally scrollable chip row, product cards stay two-up with size choices visible, catalogue search and sort remain easy to reach, and product pages keep Buy now and Add to bag at the bottom within the safe area. Validate at 320, 375, 430, 768, 1024, 1440 and 1920 pixels; no horizontal page scroll is acceptable.

## Motion and accessibility

- Simple control transitions stay near 150–300ms. Hero motion is limited to one entrance treatment.
- Honor `prefers-reduced-motion` for transitions, scroll behavior and animation.
- Keep a visible 3px focus outline with a 3px offset, semantic landmarks, labeled inputs, accessible dialog names and descriptive image alt text.
- Keep controls keyboard-operable and avoid text or icon-only actions without an accessible name.

## Content and commerce truth

- Products, prices, discounts, variants, stock, verified reviews and tracking details come from Django data.
- A discount is shown only when the stored original price exceeds the current price.
- The homepage bestseller label reflects paid order data; without sales it uses the MENVI selection.
- Only approved, purchase-eligible reviews appear. Never add sample ratings or testimonials to the live storefront.
- Shipping price and free-shipping threshold are configuration-driven. Delivery timing, returns, exchanges and cancellations stay uncommitted until MENVI supplies the actual terms.
- Razorpay payment status is confirmed server-side. Do not describe a browser redirect or payment modal as payment success.

## Source of truth

- Global tokens and shared components: `store/static/store/css/store.css`
- Homepage composition and responsive art direction: `store/static/store/css/home.css`
- Shared navigation, footer and newsletter: `store/templates/store/base.html`
- Live product, cart, checkout and order views: Django templates under `store/templates/store/`
- Catalogue, inventory and order truth: Django models in `store/models.py`
