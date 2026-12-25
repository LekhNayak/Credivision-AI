"use client";

import { useRouter } from "next/navigation";
import type { FormEvent } from "react";
import { Brand } from "@/components/shell/brand";
import { DemoBanner } from "@/components/shell/demo-banner";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { TextField } from "@/components/ui/field";
import { staffApi, unwrap } from "@/lib/api/client";
import { homeFor } from "./logic";
import { NoticeBar, useAction } from "./page";

export function Login() {
  const router = useRouter();
  const { busy, notice, run } = useAction();

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = { email: String(form.get("email")), password: String(form.get("password")) };
    void run("login", async () => {
      const me = await unwrap(staffApi.POST("/api/v1/staff/login", { body }));
      router.replace(homeFor(me.role));
    });
  };

  return (
    <>
      <DemoBanner text="Demo: use fictional data only" />
      <main className="mx-auto flex max-w-content flex-col gap-4 px-4 py-12">
        <Brand />
        <Card>
          <h1 className="mb-4 text-xl font-semibold">Staff sign in</h1>
          <form onSubmit={submit} className="flex flex-col gap-4">
            <TextField label="Email" name="email" type="email" autoComplete="username" required />
            <TextField
              label="Password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
            />
            <NoticeBar notice={notice} />
            <Button type="submit" size="lg" loading={busy === "login"}>
              Sign in
            </Button>
          </form>
        </Card>
      </main>
    </>
  );
}
