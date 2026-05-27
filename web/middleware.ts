import { NextRequest, NextResponse } from "next/server";

const USER = "admin";
const PASSWORD = process.env.AUTH_PASSWORD ?? "";
const COOKIE_NAME = "auth_session";

async function sha256Hex(value: string): Promise<string> {
  const data = new TextEncoder().encode(value);
  const hashBuffer = await crypto.subtle.digest("SHA-256", data);
  const hashArray = Array.from(new Uint8Array(hashBuffer));
  return hashArray.map((b) => b.toString(16).padStart(2, "0")).join("");
}

function decodeBase64(value: string): string {
  try {
    return atob(value);
  } catch {
    return "";
  }
}

export async function middleware(req: NextRequest) {
  if (!PASSWORD) return NextResponse.next();

  const expectedHash = await sha256Hex(PASSWORD);

  const tokenParam = req.nextUrl.searchParams.get("token");
  if (tokenParam) {
    const decoded = decodeBase64(tokenParam);
    if (decoded === PASSWORD) {
      const url = req.nextUrl.clone();
      url.searchParams.delete("token");
      const res = NextResponse.redirect(url);
      res.cookies.set(COOKIE_NAME, expectedHash, {
        httpOnly: true,
        sameSite: "lax",
        path: "/",
      });
      return res;
    }
    return new NextResponse("Unauthorized", { status: 401 });
  }

  const sessionCookie = req.cookies.get(COOKIE_NAME)?.value;
  if (sessionCookie && sessionCookie === expectedHash) {
    return NextResponse.next();
  }

  const auth = req.headers.get("authorization") ?? "";
  if (auth.startsWith("Basic ")) {
    const decoded = decodeBase64(auth.slice(6));
    const colon = decoded.indexOf(":");
    if (
      colon !== -1 &&
      decoded.slice(0, colon) === USER &&
      decoded.slice(colon + 1) === PASSWORD
    ) {
      return NextResponse.next();
    }
  }

  return new NextResponse("Unauthorized", {
    status: 401,
    headers: { "WWW-Authenticate": 'Basic realm="Agent Lab"' },
  });
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|health).*)"],
};
