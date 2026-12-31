// Made once: a formatter is slow to create, and a page shows dozens of amounts.
const [whole, exact] = [0, 2].map(
  (minimumFractionDigits) =>
    new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      minimumFractionDigits,
      maximumFractionDigits: 2,
    }),
) as [Intl.NumberFormat, Intl.NumberFormat];

/** Money is integer paise everywhere. Format it only for display (UX-05). */
export function rupees(paise: number): string {
  return (paise % 100 === 0 ? whole : exact).format(paise / 100);
}

export function percent(bps: number): string {
  return `${(bps / 100).toFixed(2)}%`;
}

export function dateTime(iso: string, locale = "en"): string {
  return new Intl.DateTimeFormat(`${locale}-IN-u-nu-latn`, {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Kolkata",
  }).format(new Date(iso));
}
