"use client";

import { Camera, FileUp } from "lucide-react";
import { useTranslations } from "next-intl";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Alert, Badge } from "@/components/ui/status";
import { ApiError, type applicantApi, type Schemas, unwrap } from "@/lib/api/client";
import { cx } from "@/lib/cx";
import { useResource } from "@/lib/use-resource";
import { granted, useConsents } from "./consent";
import { ContactCard } from "./contact";
import { once, useApplication } from "./context";
import {
  type CameraProblem,
  cameraProblem,
  drawFrame,
  limitFrames,
  MAX_FILE_BYTES,
  stopStream,
  toJpeg,
} from "./media";
import { Actions, ConfirmButton, Loaded, ProblemAlert, Screen, useAction } from "./parts";
import { Preview } from "./permissions";
import { asApiError, oneOf, REJECT_CODES } from "./problems";

type Kind = "PAN_CARD" | "ADMISSION_LETTER" | "SELFIE";
type Documents = Schemas["DocumentList"];

export function useDocuments() {
  const { api } = useApplication();
  return useResource(() => unwrap(api.GET("/api/v1/me/documents")));
}

async function upload(api: typeof applicantApi, kind: Kind, file: Blob, frames: Blob[] = []) {
  if (file.size > MAX_FILE_BYTES) throw new ApiError("FILE_TOO_LARGE", "Too large", 413);
  const form = new FormData();
  form.set("type", kind);
  form.set("file", file);
  for (const frame of frames) form.append("frames", frame, "frame.jpg");
  return unwrap(
    api.POST("/api/v1/me/documents", {
      params: once(),
      body: form as unknown as Schemas["Body_upload_document"], // the client sends a form as it is
    }),
  );
}

const isAccepted = (list: Documents, kind: Kind) =>
  list.required.some((item) => item.type === kind && item.accepted);

/** A blocked button loses the focus, so the card takes it and is read out again (UX-03). */
const focusCard = (kind: Kind) => document.getElementById(`document-${kind}`)?.focus();

/** The card around each document: its state, the last refusal and how to send a better one. */
function DocumentCard({
  kind,
  list,
  busy,
  problem,
  children,
}: {
  kind: Kind;
  list: Documents;
  busy: boolean;
  problem: unknown;
  children: ReactNode;
}) {
  const t = useTranslations();
  const accepted = isAccepted(list, kind);
  const last = list.items.findLast((item) => item.type === kind);
  return (
    <Card id={`document-${kind}`} tabIndex={-1} className="flex flex-col gap-3">
      <div>
        <CardHeader
          title={t(`documents.${kind}.title`)}
          aside={
            <span key={String(accepted)} className={cx("block", accepted && "animate-settle")}>
              <Badge tone={accepted ? "success" : "neutral"}>
                {t(accepted ? "documents.accepted" : "documents.todo")}
              </Badge>
            </span>
          }
        />
        <p className="text-sm text-text-muted">{t(`documents.${kind}.help`)}</p>
      </div>
      {busy ? (
        <p role="status" className="text-sm font-medium">
          {t("documents.sending")}
        </p>
      ) : (
        !problem && // a newer file failed before it got that far
        last?.status === "REJECTED" && (
          <Alert tone="danger" title={t("documents.rejected")}>
            {t(`reject.${oneOf(REJECT_CODES, last.reject_code) ?? "UNREADABLE"}`)}
          </Alert>
        )
      )}
      <ProblemAlert error={problem} />
      {/* The buttons line up across cards of different length. */}
      <div className="mt-auto flex flex-col gap-3">{children}</div>
    </Card>
  );
}

/** Opens the file picker. The input itself is hidden, so the button carries the name and focus. */
function FileButton({
  label,
  accept,
  primary,
  disabled,
  onFile,
}: {
  label: string;
  accept: string;
  primary?: boolean;
  disabled: boolean;
  onFile: (file: File) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <Button
        variant={primary ? "primary" : "outline"}
        disabled={disabled}
        onClick={() => input.current?.click()}
      >
        <FileUp aria-hidden className="size-4" />
        {label}
      </Button>
      <input
        ref={input}
        type="file"
        accept={accept}
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = ""; // choosing the same file again must work
          if (file) onFile(file);
        }}
      />
    </>
  );
}

export function UploadCard({
  kind,
  list,
  onSent,
}: {
  kind: "PAN_CARD" | "ADMISSION_LETTER";
  list: Documents;
  onSent: () => Promise<void>;
}) {
  const t = useTranslations("documents");
  const { api } = useApplication();
  const { busy, problem, run } = useAction();
  return (
    <DocumentCard kind={kind} list={list} busy={busy} problem={problem}>
      <div>
        <FileButton
          label={t(isAccepted(list, kind) ? `${kind}.replace` : `${kind}.choose`)}
          accept="image/jpeg,image/png,application/pdf"
          disabled={busy}
          onFile={(file) =>
            void run(async () => {
              await upload(api, kind, file);
              await onSent();
              focusCard(kind);
            })
          }
        />
      </div>
    </DocumentCard>
  );
}

const EXTRA_FRAMES = 5;
const FRAME_GAP_MS = 250;
const TRIES_BEFORE_OFFICER = 2;

/** A photo from the live camera with a few extra frames. No gesture is asked for (FAC-05). */
function SelfieCard({ list, onSent }: { list: Documents; onSent: () => Promise<void> }) {
  const t = useTranslations("documents");
  const { api } = useApplication();
  const { busy, problem, run } = useAction();
  const consents = useConsents();
  const [stream, setStream] = useState<MediaStream>();
  const [failed, setFailed] = useState<CameraProblem>();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => () => stopStream(stream), [stream]);

  const accepted = isAccepted(list, "SELFIE");
  const rejected = list.items.filter(
    (item) => item.type === "SELFIE" && item.status === "REJECTED",
  ).length;
  const faceCheck = consents.data?.items.find((item) => item.purpose === "FACE_CHECK");
  const canSkip = granted(consents.data, "FACE_CHECK");

  const opening = useRef(false);
  const open = async () => {
    if (opening.current) return; // a double press would open a second stream
    opening.current = true;
    setFailed(undefined);
    try {
      setStream(await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user" } }));
    } catch (error) {
      setFailed(cameraProblem(error));
    }
    opening.current = false;
  };
  const send = (file: Blob, frames: Blob[] = []) =>
    run(async () => {
      await upload(api, "SELFIE", file, frames);
      await onSent();
      focusCard("SELFIE");
    });
  const takePhoto = async () => {
    const video = box.current?.querySelector("video");
    if (!video?.videoWidth) return;
    void run(async () => {
      const photo = drawFrame(video, 1280);
      const extra: HTMLCanvasElement[] = [];
      while (extra.length < EXTRA_FRAMES) {
        await new Promise((resolve) => setTimeout(resolve, FRAME_GAP_MS));
        extra.push(drawFrame(video, 640));
      }
      setStream(undefined);
      const [selfie, ...frames] = await Promise.all([
        toJpeg(photo, 0.92),
        ...extra.map((frame) => toJpeg(frame, 0.8)),
      ]);
      await upload(api, "SELFIE", selfie, limitFrames(frames));
      await onSent();
      focusCard("SELFIE");
    });
  };

  return (
    <DocumentCard kind="SELFIE" list={list} busy={busy} problem={problem}>
      {consents.data && !canSkip && (
        <p className="text-sm text-text-muted">{t("noFaceCheck")}</p>
      )}
      {failed && (
        <Alert tone="warning" title={t(`camera.${failed}`)}>
          {t("camera.fallback")}
        </Alert>
      )}
      {stream && (
        <div ref={box}>
          <Preview stream={stream} label={t("camera.preview")} />
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {stream ? (
          <Button loading={busy} onClick={() => void takePhoto()}>
            <Camera aria-hidden className="size-4" />
            {t("camera.take")}
          </Button>
        ) : (
          <Button
            variant={accepted ? "outline" : "primary"}
            loading={busy}
            onClick={() => void open()}
          >
            <Camera aria-hidden className="size-4" />
            {t(accepted || rejected ? "camera.again" : "camera.open")}
          </Button>
        )}
        <FileButton
          label={t("camera.file")}
          accept="image/jpeg,image/png"
          disabled={busy}
          onFile={(file) => {
            setStream(undefined);
            void send(file);
          }}
        />
      </div>
      {!accepted && rejected >= TRIES_BEFORE_OFFICER && canSkip && faceCheck && (
        <Alert
          tone="info"
          title={t("officer.title")}
          action={
            <ConfirmButton
              label={t("officer.use")}
              title={t("officer.title")}
              confirm={t("officer.confirm")}
              onConfirm={async () =>
                consents.setData(
                  await unwrap(
                    api.POST("/api/v1/me/consents/{consent_id}/withdraw", {
                      params: { ...once(), path: { consent_id: faceCheck.id } },
                    }),
                  ),
                )
              }
            >
              <p>{t("officer.more")}</p>
            </ConfirmButton>
          }
        >
          {t("officer.body")}
        </Alert>
      )}
    </DocumentCard>
  );
}

export function DocumentsScreen() {
  const t = useTranslations("documents");
  const documents = useDocuments();
  return (
    <Screen title={t("title")} lead={t("lead")}>
      <Loaded resource={documents}>
        {(list) => <DocumentTasks list={list} reload={documents.reload} />}
      </Loaded>
    </Screen>
  );
}

function DocumentTasks({ list, reload }: { list: Documents; reload: () => Promise<void> }) {
  const t = useTranslations("documents");
  const { api, application, advance } = useApplication();
  const { busy, problem, run } = useAction();
  const code = problem && asApiError(problem).code;
  const fixed =
    (code === "CONTACT_REQUIRED" && application.contact) ||
    (code === "DOCUMENTS_REQUIRED" && list.required.every((item) => item.accepted));

  const submit = () =>
    run(async () => {
      try {
        await advance(await unwrap(api.POST("/api/v1/me/documents/submit", { params: once() })));
      } catch (error) {
        const { code: why, details } = asApiError(error);
        const missing = (details.missing ?? []) as string[];
        const id = why === "CONTACT_REQUIRED" ? "contact" : `document-${missing[0]}`;
        document.getElementById(id)?.focus();
        throw error;
      }
    });
  return (
    <>
      <ContactCard needed={code === "CONTACT_REQUIRED"} />
      <div className="grid gap-4 xl:grid-cols-3">
        <UploadCard kind="PAN_CARD" list={list} onSent={reload} />
        <UploadCard kind="ADMISSION_LETTER" list={list} onSent={reload} />
        <SelfieCard list={list} onSent={reload} />
      </div>
      <ProblemAlert error={fixed ? undefined : problem} />
      <Actions note={t("submitHelp")}>
        <Button size="lg" loading={busy} onClick={() => void submit()}>
          {t("submit")}
        </Button>
      </Actions>
    </>
  );
}
