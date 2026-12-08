# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

The connected commerce storefront is Django with Python, server-rendered templates, CSS and vanilla JavaScript. SQLite is used for local development; PostgreSQL is supported through environment configuration. `frontend/` is a separate, unconnected Next.js visual preview and does not place real orders.

## Users

Young men shopping MENVI Fashions menswear from India. Shoppers need to compare real catalogue items, choose size and colour, understand delivery costs, and place an order without friction.

## Product Purpose

Help customers discover MENVI clothing, select available product variants and complete a clear, trustworthy shopping journey. Store staff manage products, size stock, offers, reviews and order fulfilment in Django.

## Positioning

MENVI Fashions is a premium, minimal streetwear brand for young men. The store carries a mixed catalogue including oversized tees, regular-fit T-shirts, prints and hoodies. The user-confirmed contact details are `8668008959` and `menvifashions@gmail.com`.

## Operating Context

The Django catalogue and database are the source of truth for product names, prices, inventory, images and order status. Guest checkout supports cash on delivery. Online payment is available only when Razorpay credentials are configured, and orders become paid after server-side signature and captured-payment verification. Card details are not stored by MENVI.

Newsletter consent is saved in Django, but an outbound email delivery service has not been configured. SMS OTP is sent only when a legitimate provider is configured; local development may use a temporary debug OTP.

## Capabilities and Constraints

- Product browsing supports search, category, size, colour, price, sorting and pagination.
- Cart totals use current database prices, stock, coupons and configured shipping charges.
- Wishlist is session-backed; customer accounts, guest checkout, COD orders, order history and staff order management are server-backed.
- Product details, size measurements, verified reviews and fulfilment tracking appear only when the database contains those details.
- Reviews require an eligible purchase, staff approval and are shown publicly only when approved.
- Delivery lead times, serviceability, returns, exchanges and cancellations are not confirmed. The public policy pages must remain transparent until the business supplies those terms.
- Production requires environment-managed secrets, an HTTPS deployment, PostgreSQL configuration, Razorpay credentials and a configured email/SMS provider for those services.

## Brand Commitments

The user specified MENVI Fashions, men's streetwear, and a premium minimal editorial direction. Use black `#0B0B0B`, champagne gold `#C8A96A`, ivory `#F5F1E8`, charcoal `#242424` and white `#FFFFFF` as the brand palette. Pair self-hosted Manrope with Cormorant Garamond accents, generous spacing and large real product imagery. Do not invent product details, customer reviews, promotional terms or delivery promises.

## Product Principles

- Keep catalogue data, prices, available sizes and order state accurate and understandable.
- Make guest shopping, variant selection and checkout work on touch screens and keyboards.
- Be direct about what is configured and what customers should confirm with MENVI.
- Preserve the Django store as the real commerce surface; keep the Next.js preview clearly separate.

## Accessibility & Inclusion

Use semantic HTML, visible focus, keyboard-accessible controls, labeled forms, useful image alt text, reduced-motion support and readable contrast. Validate responsive layouts at 320, 375, 430, 768, 1024, 1440 and 1920 CSS pixels.
