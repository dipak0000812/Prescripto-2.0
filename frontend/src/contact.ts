import { getRuntimeConfig } from "./runtimeConfig";

export function contactPhoneE164(): string {
  return (
    getRuntimeConfig().contactPhone?.trim() ??
    import.meta.env.VITE_CONTACT_PHONE?.trim() ??
    ""
  );
}

export function contactPhoneConfigured(): boolean {
  const phone = contactPhoneE164();
  return phone.replace(/\D/g, "").length >= 10;
}

export function formatContactPhone(e164: string): string {
  const digits = e164.replace(/\D/g, "");
  if (digits.length === 12 && digits.startsWith("91")) {
    if (["11", "20", "22", "80"].includes(digits.slice(2, 4))) {
      return `+91-${digits.slice(2, 4)}-${digits.slice(4, 8)}-${digits.slice(8)}`;
    }
    return `+91 ${digits.slice(2, 7)} ${digits.slice(7)}`;
  }
  if (digits.length === 10) {
    return `+91 ${digits.slice(0, 5)} ${digits.slice(5)}`;
  }
  return e164;
}

export function contactPhoneDisplay(): string {
  return formatContactPhone(contactPhoneE164());
}

export function contactPhoneTelUri(): string {
  const digits = contactPhoneE164().replace(/\D/g, "");
  return digits.startsWith("91") ? `tel:+${digits}` : `tel:+91${digits}`;
}
