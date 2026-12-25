"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";
import { useState } from "react";
import { buttonClass } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { LoadingState } from "@/components/ui/states";
import { Alert } from "@/components/ui/status";
import { type Schemas, unwrap } from "@/lib/api/client";
import { LiveCall, SimulatedCall } from "./call";
import { granted, useConsents } from "./consent";
import { once, useApplication } from "./context";
import { Loaded, Screen } from "./parts";
import { DevicesStep, LocationStep } from "./permissions";

/** The officer's video call (section 9.2), as the applicant sees it. */
export function KycScreen() {
  const t = useTranslations("kyc");
  const { api, application, reload } = useApplication();
  const consents = useConsents();
  const [call, setCall] = useState<Schemas["KycJoinView"]>();
  const [ended, setEnded] = useState(false);
  const { can_join: canJoin, blocked_reason: blocked } = application.kyc ?? {
    can_join: false,
    blocked_reason: null,
  };

  // A dropped call is never resumed: the officer starts a new one, which needs a new location
  // check (KYC-08). Until then the old call must not offer to be joined again.
  if (ended && blocked === "LOCATION_NEEDED") setEnded(false);
  if (call && !canJoin) {
    setCall(undefined);
    setEnded(blocked !== "LOCATION_NEEDED");
  }

  const join = async () => {
    setCall(await unwrap(api.POST("/api/v1/me/kyc/join", { params: once() })));
  };

  if (call) {
    return (
      <Screen title={t("callTitle")} lead={t("callLead")}>
        {call.livekit.simulated ? (
          <SimulatedCall recording={call.recording} withAgent={false} />
        ) : (
          <LiveCall
            join={call.livekit}
            recording={call.recording}
            withAgent={false}
            onEnd={() => {
              setCall(undefined);
              setEnded(true);
              void reload();
            }}
          />
        )}
      </Screen>
    );
  }
  if (ended) {
    return (
      <Screen key="ended" title={t("endedTitle")} lead={t("endedBody")}>
        <LoadingState label={t("waitingNew")} />
      </Screen>
    );
  }
  if (canJoin) {
    return (
      <Screen key="join" title={t("title")} lead={t("officerReady")}>
        <DevicesStep onJoin={join} />
      </Screen>
    );
  }
  if (blocked === "LOCATION_NEEDED") {
    return (
      <Screen key="location" title={t("title")} lead={t("officerReady")}>
        <Loaded resource={consents}>
          {(list) =>
            granted(list, "LOCATION") ? <LocationStep session="KYC" onDone={reload} /> : <NoLocation />
          }
        </Loaded>
      </Screen>
    );
  }
  if (blocked === "LOCATION_REVIEW") {
    return (
      <Screen key="blocked" title={t("blockedTitle")} lead={t("blockedBody")}>
        <LocationStep session="KYC" onDone={reload} />
      </Screen>
    );
  }
  return (
    <Screen key="wait" title={t("title")} lead={t("waitLead")}>
      <LoadingState label={t("waiting")} />
      <Card>
        <CardHeader title={t("prepare")} />
        <ul className="flex list-disc flex-col gap-2 pl-5 text-sm">
          {(["pan", "place", "alone", "location", "recorded"] as const).map((tip) => (
            <li key={tip}>{t(`tips.${tip}`)}</li>
          ))}
        </ul>
      </Card>
    </Screen>
  );
}

function NoLocation() {
  const t = useTranslations("kyc");
  return (
    <Alert
      tone="warning"
      title={t("noLocationTitle")}
      action={
        <Link href="/apply/consent" className={buttonClass()}>
          {t("openConsents")}
        </Link>
      }
    >
      {t("noLocationBody")}
    </Alert>
  );
}
