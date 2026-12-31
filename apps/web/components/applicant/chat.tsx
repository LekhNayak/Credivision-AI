"use client";

import { SendHorizontal } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { TextField } from "@/components/ui/field";
import { LANGUAGES } from "@/i18n/locales";
import { cx } from "@/lib/cx";
import { type Schemas, unwrap } from "@/lib/api/client";
import { useApplication } from "./context";
import { ProblemAlert, useAction } from "./parts";
import { asApiError } from "./problems";

export type Interview = Schemas["InterviewView"];
type Reply = Schemas["TurnResponse"];
type Line = { id: string; mine: boolean; text: string; lang: string };

/** One answer and its IDs. The same IDs go with every retry, so the API counts it once (INT-13). */
type Draft = { text: string; turn: string; key: string; sent?: true };
const newDraft = (text = ""): Draft => ({
  text,
  turn: `w-${crypto.randomUUID()}`,
  key: crypto.randomUUID(),
});
const draftName = (interview: string) => `cv_draft_${interview}`;

function savedDraft(interview: string): Draft {
  const saved = sessionStorage.getItem(draftName(interview));
  return saved ? (JSON.parse(saved) as Draft) : newDraft();
}

export function Progress({ value }: { value: Schemas["Progress"] }) {
  const t = useTranslations("interview");
  const label = t("progress", { completed: value.completed, total: value.total });
  return (
    <div className="flex flex-col gap-1.5">
      <p className="text-xs text-text-muted tabular-nums">{label}</p>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuenow={value.completed}
        aria-valuemin={0}
        aria-valuemax={value.total}
        className="h-2 overflow-hidden rounded-full border border-border-control bg-bg"
      >
        <div
          className="h-full bg-primary transition-[width] duration-(--cv-duration-slow) ease-out"
          style={{ width: `${(100 * value.completed) / value.total}%` }}
        />
      </div>
    </div>
  );
}

/** Earlier turns, then the current question unless the last turn already asks it. */
function linesOf(interview: Interview): Line[] {
  const lines = interview.turns.map((turn) => ({
    id: turn.id,
    mine: turn.speaker === "APPLICANT",
    text: turn.text,
    lang: turn.language,
  }));
  const last = lines.at(-1);
  if (last && !last.mine && last.text.endsWith(interview.reply_text)) return lines;
  return [
    ...lines,
    { id: "question", mine: false, text: interview.reply_text, lang: interview.language },
  ];
}

export function Chat({
  interview,
  onReply,
  onStale,
}: {
  interview: Interview;
  onReply: (reply: Reply) => Promise<void>;
  /** The log here may miss a turn, or the interview is over. Load it again. */
  onStale: () => Promise<void>;
}) {
  const t = useTranslations("interview");
  const { api } = useApplication();
  const locale = useLocale();
  const { busy, problem, run } = useAction();
  const [extra, setExtra] = useState<Line[]>([]);
  const [progress, setProgress] = useState(interview.progress);
  const [loaded, setLoaded] = useState(interview);
  if (loaded !== interview) {
    // A fresh copy holds every turn so far.
    setLoaded(interview);
    setExtra([]);
    setProgress(interview.progress);
  }
  const [draft, setDraft] = useState(() => savedDraft(interview.id));
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const lines = [...linesOf(interview), ...extra];

  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines.length]);

  const keep = (next: Draft) => {
    setDraft(next);
    sessionStorage.setItem(draftName(interview.id), JSON.stringify(next));
  };
  // An answer that was sent but not acknowledged keeps its IDs until its words change.
  const type = (text: string) => keep(draft.sent ? newDraft(text) : { ...draft, text });

  const send = (event?: FormEvent) => {
    event?.preventDefault();
    const text = draft.text.trim();
    if (!text || busy) return;
    const retry = draft.sent;
    keep({ ...draft, sent: true });
    void run(async () => {
      let reply: Reply;
      try {
        reply = await unwrap(
          api.POST("/api/v1/me/interviews/{interview_id}/turns", {
            params: {
              path: { interview_id: interview.id },
              header: { "idempotency-key": draft.key },
            },
            body: {
              client_turn_id: draft.turn,
              text,
              language: LANGUAGES.find((item) => item.locale === locale)!.language,
            },
          }),
        );
      } catch (error) {
        const { code } = asApiError(error);
        if (code === "INTERVIEW_ENDED" || code === "CONSENT_REQUIRED") await onStale();
        throw error;
      }
      sessionStorage.removeItem(draftName(interview.id));
      setDraft(newDraft());
      setProgress(reply.progress);
      if (retry) {
        await onStale(); // the first try may have been saved too
      } else {
        setExtra((old) => [
          ...old,
          { id: draft.turn, mine: true, text, lang: locale },
          { id: `${draft.turn}-reply`, mine: false, text: reply.reply_text, lang: reply.reply_language },
        ]);
      }
      await onReply(reply);
      input.current?.focus();
    });
  };

  return (
    <div className="flex flex-col gap-3">
      <Progress value={progress} />
      <div
        ref={box}
        role="log"
        aria-label={t("log")}
        tabIndex={0}
        className="flex max-h-96 min-h-64 flex-col gap-3 overflow-y-auto rounded-lg border border-border bg-surface-sunken p-3 motion-safe:scroll-smooth lg:h-[48dvh] lg:max-h-none lg:p-4"
      >
        {lines.map((line) => (
          <div
            key={line.id}
            className={cx(
              "max-w-content animate-arrive rounded-md p-3 text-sm shadow-sm",
              line.mine ? "ml-8 self-end bg-primary text-on-primary" : "mr-8 self-start border border-border bg-bg",
            )}
          >
            <p className="text-xs font-semibold">{t(line.mine ? "you" : "assistant")}</p>
            <p lang={line.lang} className="break-words whitespace-pre-wrap">
              {line.text}
            </p>
          </div>
        ))}
        {busy && (
          <p className="flex animate-arrive items-center gap-2 text-xs text-text-muted">
            <span aria-hidden className="flex gap-1">
              {[0, 200, 400].map((ms) => (
                <span
                  key={ms}
                  style={{ animationDelay: `${ms}ms` }}
                  className="size-1.5 animate-pulse rounded-full bg-text-subtle"
                />
              ))}
            </span>
            <span>{t("thinking")}</span>
          </p>
        )}
      </div>
      <ProblemAlert error={problem} onRetry={() => send()} />
      <form onSubmit={send} className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="flex-1">
          <TextField
            ref={input}
            label={t("answer")}
            value={draft.text}
            onChange={(event) => type(event.target.value)}
            readOnly={busy}
            maxLength={2000}
            autoComplete="off"
            enterKeyHint="send"
          />
        </div>
        <Button type="submit" className="sm:min-h-11" loading={busy} disabled={!draft.text.trim()}>
          {t("send")}
          <SendHorizontal aria-hidden className="size-4" />
        </Button>
      </form>
    </div>
  );
}
