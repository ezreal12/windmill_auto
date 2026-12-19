import * as crypto from "crypto";

export async function main(
  topic: string,
  keywords: string[] = [],
  recipient_email: string,
  sheets_id: string
): Promise<{
  is_valid: boolean;
  error_message?: string;
  normalized_topic?: string;
  keywords?: string[];
  run_id?: string;
  created_at?: string;
}> {
  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  if (!emailRegex.test(recipient_email)) {
    return { is_valid: false, error_message: `유효하지 않은 이메일: ${recipient_email}` };
  }

  const trimmedTopic = topic.trim();
  if (trimmedTopic.length < 3) {
    return { is_valid: false, error_message: "topic은 3자 이상이어야 합니다." };
  }
  if (trimmedTopic.length > 500) {
    return { is_valid: false, error_message: "topic은 500자를 초과할 수 없습니다." };
  }

  if (!sheets_id || sheets_id.trim().length < 20) {
    return { is_valid: false, error_message: "sheets_id가 유효하지 않습니다. (최소 20자 이상)" };
  }

  const today = new Date().toISOString().slice(0, 10);
  const run_id = crypto
    .createHash("sha256")
    .update(trimmedTopic + today)
    .digest("hex")
    .slice(0, 16);

  const cleanedKeywords = keywords
    .filter((k) => k.trim().length > 0)
    .map((k) => k.trim());

  return {
    is_valid: true,
    normalized_topic: trimmedTopic,
    keywords: cleanedKeywords,
    run_id,
    created_at: new Date().toISOString(),
  };
}
