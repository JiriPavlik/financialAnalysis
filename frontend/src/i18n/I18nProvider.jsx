import { IntlProvider } from "react-intl";
import { DEFAULT_LOCALE, MESSAGES, pickLocale } from "./locales.js";

export default function I18nProvider({ locale = pickLocale(), onError, children }) {
  return (
    <IntlProvider locale={locale} defaultLocale={DEFAULT_LOCALE} messages={MESSAGES[locale]} onError={onError}>
      {children}
    </IntlProvider>
  );
}
