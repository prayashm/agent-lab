import { NextRequest, NextResponse } from "next/server";

const USER = "admin";
const PASSWORD = process.env.AUTH_PASSWORD ?? "";

export function middleware(req: NextRequest) {
  if (!PASSWORD) return NextResponse.next();

  const auth = req.headers.get("authorization") ?? "";
  if (auth.startsWith("Basic ")) {
    const decoded = Buffer.from(auth.slice(6), "base64").toString();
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
  matcher: ["/((?!_next/static|_next/image|favicon.ico|healthz).*)"],
};
