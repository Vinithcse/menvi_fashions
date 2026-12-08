"use client";

import * as AccordionPrimitive from "@radix-ui/react-accordion";
import { CaretDown } from "@phosphor-icons/react";

export const Accordion = AccordionPrimitive.Root;
export const AccordionItem = (props: React.ComponentProps<typeof AccordionPrimitive.Item>) => <AccordionPrimitive.Item className="accordion-item" {...props} />;
export const AccordionTrigger = ({ children, ...props }: React.ComponentProps<typeof AccordionPrimitive.Trigger>) => <AccordionPrimitive.Header className="accordion-header"><AccordionPrimitive.Trigger className="accordion-trigger" {...props}>{children}<CaretDown className="accordion-chevron" size={17} /></AccordionPrimitive.Trigger></AccordionPrimitive.Header>;
export const AccordionContent = ({ children, ...props }: React.ComponentProps<typeof AccordionPrimitive.Content>) => <AccordionPrimitive.Content className="accordion-content" {...props}><div className="accordion-content-inner">{children}</div></AccordionPrimitive.Content>;
