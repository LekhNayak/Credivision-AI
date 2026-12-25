import type messages from "./en.json";

/** Text keys are checked by the compiler. tests/messages.test.ts keeps the languages equal. */
declare module "next-intl" {
  interface AppConfig {
    Messages: typeof messages;
  }
}
