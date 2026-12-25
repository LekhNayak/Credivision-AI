/** Hindi and Marathi keyboards may type ०-९. */
export function latinDigits(text: string): string {
  return text.replace(/[०-९]/g, (digit) => String(digit.charCodeAt(0) - 0x0966));
}

/** "3,50,000.50" becomes 35000050. It joins digits, so no floating-point number is involved. */
export function parseRupees(text: string): number | null {
  const match = /^(\d{1,11})(?:\.(\d{1,2}))?$/.exec(latinDigits(text).replace(/[₹,\s]/g, ""));
  return match ? Number(match[1] + (match[2] ?? "").padEnd(2, "0")) : null;
}

/** The plain text for an input box. parseRupees reads it back unchanged. */
export function rupeeText(paise: number): string {
  const rest = paise % 100;
  const whole = String((paise - rest) / 100);
  return rest ? `${whole}.${String(rest).padStart(2, "0")}` : whole;
}
