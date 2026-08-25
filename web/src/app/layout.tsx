import type { Metadata } from "next";

import DemoNoticeBanner from "@/components/DemoNoticeBanner";

import "./globals.css";

export const metadata: Metadata = {
  title: "Baton",
  description: "금융 원스톱 에이전트 허브",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ko">
      <body className="min-h-screen bg-[#0a0a0a] text-neutral-300">
        <DemoNoticeBanner />
        {children}
      </body>
    </html>
  );
}
