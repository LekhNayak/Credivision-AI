/** Money is integer paise everywhere. Format it only for display (UX-05). */
export function rupees(paise: number): string {
  const whole = paise % 100 === 0;
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    minimumFractionDigits: whole ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(paise / 100);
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
