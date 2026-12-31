"use client";

import { useTranslations } from "next-intl";
import { type FormEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { TextField } from "@/components/ui/field";
import { Badge } from "@/components/ui/status";
import { unwrap } from "@/lib/api/client";
import { useApplication } from "./context";
import { latinDigits } from "./money";
import { Facts, ProblemAlert, useAction } from "./parts";

/** The same patterns as the API. A real PAN never has Z as its fourth letter (SC-08). */
const RULES = {
  phone: /^[6-9]\d{9}$/,
  email: /^[^@\s]+@[^@\s]+\.[^@\s]+$/,
  pan: /^[A-Z]{3}Z[A-Z]\d{4}[A-Z]$/,
};
type Name = keyof typeof RULES;
const NAMES = Object.keys(RULES) as Name[];
const CLEAN: Record<Name, (text: string) => string> = {
  phone: (text) => latinDigits(text).replace(/[\s-]/g, "").replace(/^\+91/, ""),
  email: (text) => text.trim(),
  pan: (text) => latinDigits(text).replace(/\s/g, "").toUpperCase(),
};
const INPUT = {
  phone: { type: "tel", autoComplete: "tel-national", inputMode: "tel" },
  email: { type: "email", autoComplete: "email", inputMode: "email" },
  pan: { type: "text", autoComplete: "off", autoCapitalize: "characters", spellCheck: false },
} as const;

/** Phone, email and PAN are typed here and never spoken (section 7.1). */
export function ContactCard({ needed }: { needed?: boolean }) {
  const t = useTranslations("contact");
  const { api, application, reload } = useApplication();
  const { busy, problem, run } = useAction();
  const saved = application.contact;
  const [open, setOpen] = useState(!saved);
  const [texts, setTexts] = useState<Record<Name, string>>({ phone: "", email: "", pan: "" });
  const [checked, setChecked] = useState(false);
  const clean = Object.fromEntries(
    NAMES.map((name) => [name, CLEAN[name](texts[name])]),
  ) as Record<Name, string>;
  const wrong = NAMES.filter((name) => !RULES[name].test(clean[name]));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setChecked(true);
    if (wrong[0]) return document.getElementsByName(wrong[0])[0]?.focus();
    void run(async () => {
      await unwrap(api.PUT("/api/v1/me/contact", { body: clean }));
      await reload();
      setOpen(false);
      document.getElementById("contact")?.focus();
    });
  };

  return (
    <Card id="contact" tabIndex={-1}>
      <CardHeader
        title={t("title")}
        aside={
          <Badge key={String(!!saved)} tone={saved ? "success" : needed ? "warning" : "neutral"}>
            {t(saved ? "done" : "todo")}
          </Badge>
        }
      />
      {saved && !open ? (
        <div className="flex flex-col items-start gap-3">
          <div className="w-full">
            <Facts
              items={[
                [t("phone.label"), saved.phone_masked],
                [t("email.label"), saved.email_masked],
                [t("pan.label"), saved.pan_masked],
              ]}
            />
          </div>
          <Button variant="outline" onClick={() => setOpen(true)}>
            {t("change")}
          </Button>
        </div>
      ) : (
        <form onSubmit={submit} noValidate className="flex flex-col gap-4">
          <p className="text-sm text-text-muted">{t("lead")}</p>
          <div className="grid gap-4 md:grid-cols-3">
            {NAMES.map((name) => (
              <TextField
                key={name}
                name={name}
                {...INPUT[name]}
                label={t(`${name}.label`)}
                help={t(`${name}.help`)}
                value={texts[name]}
                onChange={(event) => setTexts({ ...texts, [name]: event.target.value })}
                error={checked && wrong.includes(name) ? t(`${name}.error`) : undefined}
              />
            ))}
          </div>
          <ProblemAlert error={problem} />
          <div className="flex flex-wrap gap-2">
            <Button type="submit" loading={busy}>
              {t("save")}
            </Button>
            {saved && (
              <Button variant="outline" disabled={busy} onClick={() => setOpen(false)}>
                {t("cancel")}
              </Button>
            )}
          </div>
        </form>
      )}
    </Card>
  );
}
