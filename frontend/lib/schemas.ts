import { z } from "zod";

export const shippingSchema = z.object({
  fullName: z.string().trim().min(2, "Enter your full name."),
  email: z.email("Enter a valid email address."),
  phone: z.string().trim().regex(/^[6-9]\d{9}$/, "Enter a 10-digit Indian mobile number."),
  address: z.string().trim().min(8, "Add your house, street and area."),
  city: z.string().trim().min(2, "Enter your city."),
  state: z.string().trim().min(2, "Enter your state."),
  pincode: z.string().trim().regex(/^\d{6}$/, "Enter a 6-digit PIN code."),
  addressType: z.enum(["Home", "Work", "Other"]),
});

export const loginSchema = z.object({ phone: z.string().regex(/^[6-9]\d{9}$/, "Enter a valid 10-digit mobile number."), password: z.string().min(8, "Use at least 8 characters.") });
export const registerSchema = z.object({ name: z.string().trim().min(2, "Enter your name."), email: z.email("Enter a valid email address."), phone: z.string().regex(/^[6-9]\d{9}$/, "Enter a valid 10-digit mobile number."), password: z.string().min(8, "Use at least 8 characters.") });
export const contactSchema = z.object({ name: z.string().trim().min(2, "Enter your name."), email: z.email("Enter a valid email address."), topic: z.string().min(1, "Choose a topic."), message: z.string().trim().min(12, "Tell us a little more.") });
export const newsletterSchema = z.object({ email: z.email("Enter a valid email address.") });

export type ShippingValues = z.infer<typeof shippingSchema>;
