"use client";

import { Pencil, Quote } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";
import { Button, buttonClass } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox, SelectField, TextField } from "@/components/ui/field";
import { Alert, Badge, type Tone } from "@/components/ui/status";
import { cx } from "@/lib/cx";
import { type Schemas, unwrap } from "@/lib/api/client";
import { rupees } from "@/lib/format";
import { useResource } from "@/lib/use-resource";
import type messages from "@/messages/en.json";
import { once, useApplication } from "./context";
import { type Field, isMoney, isValid, ruleOf, toText, toValue, yearsAgo } from "./field-rules";
import { finishedKey } from "./interview";
import { parseRupees } from "./money";
import { Actions, Loaded, ProblemAlert, Screen, useAction } from "./parts";
import { asApiError } from "./problems";

type FieldKey = keyof (typeof messages)["fields"];
type OptionKey = keyof (typeof messages)["options"];
type Notes = Record<string, "confirm" | "fix">;

/** After the next drawing, because the field may just have moved to another section. */
const focusField = (key: string) =>
  setTimeout(() => document.getElementById(`field-${key}`)?.focus());

export function useFieldText() {
  const t = useTranslations();
  const locale = useLocale();
  return {
    label: (field: Field) => t(`fields.${field.key as FieldKey}`),
    rule: (field: Field) => {
      const { rule, min = 0, max = 0 } = ruleOf(field);
      const limits = isMoney(field) ? { min: rupees(min), max: rupees(max) } : { min, max };
      return t(`rules.${rule}`, limits);
    },
    value: (field: Field) => {
      const { type, value } = field;
      if (type === "enum") return t(`options.${value as OptionKey}`);
      if (isMoney(field)) return rupees(Number(value));
      if (type === "integer") return t("confirm.months", { count: Number(value) });
      if (type === "date")
        return new Intl.DateTimeFormat(`${locale}-IN-u-nu-latn`, {
          dateStyle: "long",
          timeZone: "UTC",
        }).format(new Date(String(value)));
      return String(value);
    },
  };
}

/** The right input for a field. Under an amount it repeats what was typed as ₹3,50,000 (UX-05). */
export function FieldInput({
  field,
  text,
  error,
  autoFocus,
  onText,
}: {
  field: Field;
  text: string;
  error?: string;
  autoFocus?: boolean;
  onText: (text: string) => void;
}) {
  const t = useTranslations();
  const { label, rule } = useFieldText();
  const common = {
    label: label(field),
    value: text,
    error,
    autoFocus,
    onChange: (event: { target: { value: string } }) => onText(event.target.value),
  };
  if (field.type === "enum") {
    return (
      <SelectField {...common}>
        <option value="">{t("confirm.select")}</option>
        {(field.options ?? []).map((option) => (
          <option key={option} value={option}>
            {t(`options.${option as OptionKey}`)}
          </option>
        ))}
      </SelectField>
    );
  }
  // The error repeats the rule, so it takes the place of the help.
  const help = error ? undefined : rule(field);
  if (field.type === "date") {
    return <TextField {...common} type="date" help={help} max={yearsAgo(18)} />;
  }
  const paise = isMoney(field) ? parseRupees(text) : null;
  return (
    <TextField
      {...common}
      inputMode={field.type === "integer" ? (isMoney(field) ? "decimal" : "numeric") : undefined}
      autoComplete="off"
      help={paise === null ? help : [`${rupees(paise)}.`, help].filter(Boolean).join(" ")}
    />
  );
}

export function ConfirmScreen() {
  const { api, application } = useApplication();
  useEffect(() => sessionStorage.removeItem(finishedKey(application.public_ref)), [application.public_ref]);
  const fields = useResource(() => unwrap(api.GET("/api/v1/me/fields")));
  return (
    <Loaded resource={fields}>
      {(list) => <Answers fields={list.items} reload={fields.reload} />}
    </Loaded>
  );
}

function Answers({ fields, reload }: { fields: Field[]; reload: () => Promise<void> }) {
  const t = useTranslations("confirm");
  const { api, advance } = useApplication();
  const { busy, problem, run } = useAction();
  // The version each critical answer had when it was ticked. A later edit makes the tick stale.
  const [ticked, setTicked] = useState<Record<string, number>>({});
  const [notes, setNotes] = useState<Notes>({});

  const save = async (edits: [Field, string][]) => {
    const results = await Promise.allSettled(
      edits.map(([field, text]) =>
        unwrap(
          api.PATCH("/api/v1/me/fields/{key}", {
            params: { path: { key: field.key } },
            body: { value: toValue(field, text)!, version: field.version },
          }),
        ),
      ),
    );
    // Also after VERSION_CONFLICT: the newer answer is the one to look at.
    await reload();
    const failed = results.find((result) => result.status === "rejected");
    if (failed) throw failed.reason;
  };

  const empty = fields.filter((field) => field.value === null);
  const filled = fields.filter((field) => field.value !== null);
  const critical = filled.filter((field) => field.critical);
  const rest = filled.filter((field) => !field.critical);
  const isTicked = (field: Field) => ticked[field.key] === field.version;

  const left = fields.filter(
    (field) =>
      notes[field.key] &&
      !isTicked(field) &&
      !(notes[field.key] === "fix" && isValid(field, field.value)),
  );

  const point = (found: Notes) => {
    setNotes(found);
    const first = [...empty, ...critical, ...rest].find((field) => found[field.key]);
    if (first) focusField(first.key);
  };
  const confirm = () => {
    const open: Notes = {
      ...Object.fromEntries(empty.map(({ key }) => [key, "fix"])),
      ...Object.fromEntries(
        critical.filter((field) => !isTicked(field)).map(({ key }) => [key, "confirm"]),
      ),
    };
    if (Object.keys(open).length) return point(open);
    setNotes({});
    void run(async () => {
      try {
        const view = await unwrap(
          api.POST("/api/v1/me/fields/confirm", {
            params: once(),
            body: { critical: ticked, confirm_non_critical: true },
          }),
        );
        await advance(view);
      } catch (error) {
        const { status, details } = asApiError(error);
        if (status === 422) {
          await reload();
          const keys = (name: string, note: Notes[string]) =>
            ((details[name] ?? []) as string[]).map((key) => [key, note]);
          point(Object.fromEntries([...keys("missing", "confirm"), ...keys("invalid", "fix")]));
        }
        throw error;
      }
    });
  };

  const group = (list: Field[], heading: string, help: string) => (
    <section className="flex flex-col gap-3">
      <div>
        <h2 className="text-base font-semibold">{heading}</h2>
        <p className="text-sm text-text-muted">{help}</p>
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        {list.map((field) => (
          <Answer
            key={field.key}
            field={field}
            note={notes[field.key]}
            ticked={isTicked(field)}
            onTick={(on) => setTicked({ ...ticked, [field.key]: on ? field.version : -1 })}
            onSave={(text) => save([[field, text]])}
          />
        ))}
      </div>
    </section>
  );

  return (
    <Screen title={t("title")} lead={t("lead")}>
      <div>
        <Link href="/apply/interview" className={buttonClass({ variant: "outline" })}>
          {t("talk")}
        </Link>
      </div>
      {empty.length > 0 && <MissingAnswers fields={empty} notes={notes} onSave={save} />}
      {critical.length > 0 && group(critical, t("critical"), t("criticalHelp"))}
      {rest.length > 0 && group(rest, t("rest"), t("restHelp"))}
      {left.length > 0 && (
        <p role="alert" className="text-sm font-medium text-danger">
          {t("open", { count: left.length })}
        </p>
      )}
      <ProblemAlert error={problem} />
      <Actions>
        <Button size="lg" loading={busy} onClick={confirm}>
          {t("submit")}
        </Button>
      </Actions>
    </Screen>
  );
}

/** Everything without a value, in one form (INT-07, INT-14). Critical ones are confirmed after. */
function MissingAnswers({
  fields,
  notes,
  onSave,
}: {
  fields: Field[];
  notes: Notes;
  onSave: (edits: [Field, string][]) => Promise<void>;
}) {
  const t = useTranslations("confirm");
  const { rule } = useFieldText();
  const { busy, problem, run } = useAction();
  const [texts, setTexts] = useState<Record<string, string>>({});
  const [checked, setChecked] = useState(false);
  const wrong = (field: Field) => !isValid(field, toValue(field, texts[field.key] ?? ""));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setChecked(true);
    const first = fields.find(wrong);
    const ready = fields.filter((field) => !wrong(field));
    if (first) focusField(first.key);
    void run(async () => {
      if (ready.length) await onSave(ready.map((field) => [field, texts[field.key]!]));
      if (!first && ready[0]) focusField(ready[0].key);
    });
  };
  return (
    <Card>
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <div>
          <h2 className="text-base font-semibold">{t("missing")}</h2>
          <p className="text-sm text-text-muted">{t("missingHelp")}</p>
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          {fields.map((field) => (
            <div
              key={field.key}
              id={`field-${field.key}`}
              tabIndex={-1}
              className="rounded-md md:last:odd:col-span-full"
            >
              <FieldInput
                field={field}
                text={texts[field.key] ?? ""}
                onText={(text) => setTexts({ ...texts, [field.key]: text })}
                error={(checked || notes[field.key]) && wrong(field) ? rule(field) : undefined}
              />
            </div>
          ))}
        </div>
        <ProblemAlert error={problem} />
        <Button type="submit" variant="outline" className="sm:self-end" loading={busy}>
          {t("saveMissing")}
        </Button>
      </form>
    </Card>
  );
}

const TONE: Record<Schemas["FieldStatus"], Tone> = {
  MISSING: "warning",
  CANDIDATE: "neutral",
  NEEDS_CLARIFICATION: "warning",
  MANUAL: "warning",
  CONFIRMED: "success",
};

function Answer({
  field,
  note,
  ticked,
  onTick,
  onSave,
}: {
  field: Field;
  note: Notes[string] | undefined;
  ticked: boolean;
  onTick: (on: boolean) => void;
  onSave: (text: string) => Promise<void>;
}) {
  const t = useTranslations("confirm");
  const { label, rule, value } = useFieldText();
  const { busy, problem, run } = useAction();
  const [draft, setDraft] = useState<string>();
  const [checked, setChecked] = useState(false);
  const wrong = draft !== undefined && !isValid(field, toValue(field, draft));

  const save = (event: FormEvent) => {
    event.preventDefault();
    setChecked(true);
    if (draft === undefined || wrong) return;
    void run(() => onSave(draft)).then((saved) => {
      if (!saved) return;
      setDraft(undefined);
      focusField(field.key);
    });
  };
  return (
    <Card
      id={`field-${field.key}`}
      tabIndex={-1}
      // A dark edge means "this one still needs you", so a tick takes it away.
      className={cx(
        "flex flex-col gap-3 transition-colors duration-(--cv-duration-normal) md:last:odd:col-span-full",
        field.critical && !ticked && "border-text",
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium text-text-muted">{label(field)}</h3>
        <span key={String(ticked)} className={cx(ticked && "animate-settle")}>
          <Badge tone={ticked ? "success" : TONE[field.status]}>
            {t(ticked ? "status.TICKED" : `status.${field.status}`)}
          </Badge>
        </span>
      </div>
      {draft === undefined ? (
        <>
          <p className="text-base font-semibold break-words tabular-nums">{value(field)}</p>
          <p className="flex items-start gap-1.5 text-xs text-text-subtle">
            {field.evidence_quote ? (
              <>
                <Quote aria-hidden className="mt-0.5 size-3.5 shrink-0" />
                <span>{t("quote", { quote: field.evidence_quote })}</span>
              </>
            ) : (
              <span>{t(field.source === "APPLICANT_EDIT" ? "typed" : "noQuote")}</span>
            )}
          </p>
          <div className="mt-auto flex flex-wrap items-center justify-between gap-2">
            {field.critical && (
              <Checkbox
                label={t("tick")}
                aria-label={`${t("tick")}: ${label(field)}`}
                checked={ticked}
                onChange={(event) => onTick(event.target.checked)}
              />
            )}
            <Button variant="outline" onClick={() => setDraft(toText(field))}>
              <Pencil aria-hidden className="size-4" />
              {t("edit")}
              <span className="sr-only">: {label(field)}</span>
            </Button>
          </div>
        </>
      ) : (
        <form onSubmit={save} noValidate className="flex flex-col gap-3">
          <FieldInput
            field={field}
            text={draft}
            autoFocus
            onText={setDraft}
            error={checked && wrong ? rule(field) : undefined}
          />
          <div className="flex flex-wrap gap-2">
            <Button type="submit" loading={busy}>
              {t("save")}
            </Button>
            <Button variant="outline" disabled={busy} onClick={() => setDraft(undefined)}>
              {t("cancel")}
            </Button>
          </div>
        </form>
      )}
      <ProblemAlert error={problem} />
      {note && !ticked && draft === undefined && (
        <Alert tone="warning" title={t(note === "fix" ? "needsFix" : "needsTick")} />
      )}
    </Card>
  );
}
