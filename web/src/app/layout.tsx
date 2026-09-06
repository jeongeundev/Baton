import type { Metadata } from "next";

import DemoNoticeBanner from "@/components/DemoNoticeBanner";
import TopNav from "@/components/TopNav";

import "./globals.css";

export const metadata: Metadata = {
  title: "Baton",
  description: "금융기관 Agent 위임 실행 네트워크",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko">
      <body className="min-h-screen bg-[#0a0a0a] text-neutral-300">
        <DemoNoticeBanner />
        <TopNav />
        {children}
      </body>
    </html>
  );
}
