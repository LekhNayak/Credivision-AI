"use client";

import { ClipboardList, Settings, ShieldCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import type { Middleware } from "openapi-fetch";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { StaffShell } from "@/components/shell/staff-shell";
import { Button } from "@/components/ui/button";
import { Alert, type Tone } from "@/components/ui/status";
import { LoadingState } from "@/components/ui/states";
import { ApiError, staffApi, unwrap } from "@/lib/api/client";
import { type Resource, useResource } from "@/lib/use-resource";
import { errorText, homeFor, humanize, navFor, type Role } from "./logic";

const ICONS = { OFFICER: ClipboardList, AUDITOR: ShieldCheck, ADMIN: Settings };

/** Signed-in staff page. The server enforces roles; this only sends people to the right place. */
export function StaffPage({
  role,
  breadcrumb,
  children,
}: {
  role: Role;
  breadcrumb: { label: string; href?: string }[];
  children: ReactNode;
}) {
  const router = useRouter();
  const me = useResource(() => unwrap(staffApi.GET("/api/v1/staff/me")));
  const signedOut = me.error?.status === 401;
  const wrongRole = me.data && me.data.role !== role ? me.data.role : undefined;

  // A session can end while a page is open, so any 401 asks again who is signed in.
  const { reload } = me;
  useEffect(() => {
    const expiry: Middleware = {
      onResponse: ({ request, response }) => {
        if (response.status === 401 && !request.url.endsWith("/staff/me")) void reload();
      },
    };
    staffApi.use(expiry);
    return () => staffApi.eject(expiry);
  }, [reload]);

  useEffect(() => {
    if (signedOut) router.replace("/staff/login");
    else if (wrongRole) router.replace(homeFor(wrongRole));
  }, [signedOut, wrongRole, router]);

  if (!me.data || signedOut || wrongRole) {
    return me.error && !signedOut ? (
      <main className="mx-auto max-w-content p-6">
        <LoadError error={me.error} retry={me.reload} />
      </main>
    ) : (
      <main>
        <LoadingState label="Loading" />
      </main>
    );
  }

  const signOut = async () => {
    // Leave the page even if the session has already ended or the network is down.
    await staffApi.POST("/api/v1/staff/logout").catch(() => undefined);
    router.replace("/staff/login");
  };
  return (
    <StaffShell
      nav={navFor(role).map((item) => ({ ...item, icon: ICONS[role] }))}
      user={{ name: me.data.display_name, role: humanize(me.data.role) }}
      onSignOut={() => void signOut()}
      breadcrumb={breadcrumb}
    >
      <div className="flex flex-col gap-4">{children}</div>
    </StaffShell>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    // On a wide screen it stays, so a decision can be made from anywhere on a long case.
    <header className="z-10 -mx-2 flex flex-wrap items-center justify-between gap-3 bg-bg px-2 py-3 lg:sticky lg:top-0">
      <div>
        <h1 className="text-xl font-semibold">{title}</h1>
        {subtitle && <p className="text-sm text-text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

export function LoadError({ error, retry }: { error: ApiError; retry: () => unknown }) {
  return (
    <Alert
      tone={error.code === "OFFLINE" ? "warning" : "danger"}
      title={errorText(error)}
      action={
        <Button variant="outline" onClick={() => void retry()}>
          Try again
        </Button>
      }
    />
  );
}

/** UX-02: loading, error and offline around the content. Old data stays visible on error. */
export function Loaded<T>({
  resource,
  children,
}: {
  resource: Resource<T>;
  children: (data: T) => ReactNode;
}) {
  const { data, error, loading, reload } = resource;
  if (loading && !data) return <LoadingState label="Loading" />;
  return (
    <>
      {error && <LoadError error={error} retry={reload} />}
      {data && children(data)}
    </>
  );
}

export type Notice = { tone: Tone; text: string };

/** One action at a time, with its error or success message. */
export function useAction() {
  const [busy, setBusy] = useState<string>();
  const [notice, setNotice] = useState<Notice>();
  const run = useCallback(async (name: string, work: () => Promise<unknown>, done?: string) => {
    setBusy(name);
    setNotice(undefined);
    try {
      await work();
      if (done) setNotice({ tone: "success", text: done });
      return true;
    } catch (error) {
      const text = error instanceof ApiError ? errorText(error) : "Something went wrong.";
      setNotice({ tone: "danger", text });
      return false;
    } finally {
      setBusy(undefined);
    }
  }, []);
  return { busy, notice, run };
}

// The button can be far down a long page, so bring its message to the person.
const bringIntoView = (element: HTMLElement | null) => element?.scrollIntoView({ block: "nearest" });

export function NoticeBar({ notice, className }: { notice?: Notice; className?: string }) {
  return notice ? (
    <div ref={bringIntoView} className={className}>
      <Alert tone={notice.tone} title={notice.text} />
    </div>
  ) : null;
}

/** openapi-fetch types want the header, so send a fresh key with each call. */
export const idempotent = () => ({ "idempotency-key": crypto.randomUUID() });

/** Signed links last five minutes, so ask only on click. The tab opens first, or it is blocked. */
export async function openSigned(load: () => Promise<{ url: string }>): Promise<void> {
  const tab = window.open("", "_blank");
  try {
    const { url } = await load();
    if (tab) {
      tab.opener = null;
      tab.location.href = url;
    } else window.location.assign(url);
  } catch (error) {
    tab?.close();
    throw error;
  }
}
