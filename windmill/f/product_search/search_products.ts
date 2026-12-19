import * as wmill from "windmill-client";

interface NaverShoppingItem {
  rank: number;
  title: string;
  image: string;
  lprice: number;
  mallName: string;
  brand: string;
  link: string;
  productId: string;
}

function stripHtml(str: string): string {
  return str
    .replace(/<[^>]+>/g, "")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#(\d+);/g, (_, n) => String.fromCharCode(Number(n)));
}

async function withRetry<T>(fn: () => Promise<T>, maxRetries = 3): Promise<T> {
  for (let attempt = 0; attempt < maxRetries; attempt++) {
    try {
      return await fn();
    } catch (err: any) {
      const status = err?.status ?? 0;
      if (status === 401) throw err;
      if ((status === 429 || status >= 500) && attempt < maxRetries - 1) {
        await new Promise(r =>
          setTimeout(r, Math.min(1000 * 2 ** attempt + Math.random() * 500, 32000))
        );
      } else {
        throw err;
      }
    }
  }
  throw new Error("최대 재시도 초과");
}

export async function main(
  keyword: string,
  display: number = 20,
  sort: "sim" | "asc" | "dsc" = "sim"
): Promise<NaverShoppingItem[]> {
  if (keyword.trim() === "") {
    throw new Error("keyword는 빈 문자열일 수 없습니다");
  }
  if (display < 1 || display > 100) {
    throw new Error("display는 1~100 범위여야 합니다");
  }
  if (!["sim", "asc", "dsc"].includes(sort)) {
    throw new Error("sort는 sim/asc/dsc 중 하나여야 합니다");
  }

  const clientId = await wmill.getVariable("u/admin/naver_client_id");
  const clientSecret = await wmill.getVariable("u/admin/naver_client_secret");

  const url =
    `https://openapi.naver.com/v1/search/shop.json` +
    `?query=${encodeURIComponent(keyword.trim())}` +
    `&display=${display}` +
    `&sort=${sort}`;

  const response = await withRetry(async () => {
    const res = await fetch(url, {
      headers: {
        "X-Naver-Client-Id": clientId,
        "X-Naver-Client-Secret": clientSecret,
      },
      signal: AbortSignal.timeout(30000),
    });

    if (!res.ok) {
      const err: any = new Error(`Naver API 오류 ${res.status}`);
      err.status = res.status;
      if (res.status === 401) {
        err.message =
          "Naver Client ID/Secret 인증 오류 — 변수 u/admin/naver_client_id, naver_client_secret 를 확인하세요";
      }
      throw err;
    }

    return res;
  });

  const data = await response.json();
  const items: any[] = data.items ?? [];

  return items.map((item: any, index: number): NaverShoppingItem => {
    const rawLprice = parseInt(item.lprice, 10);
    return {
      rank: index + 1,
      title: stripHtml(item.title ?? ""),
      image: item.image ?? "",
      lprice: isNaN(rawLprice) ? 0 : rawLprice,
      mallName: item.mallName ?? "",
      brand: item.brand || item.maker || "",
      link: item.link ?? "",
      productId: item.productId ?? "",
    };
  });
}
