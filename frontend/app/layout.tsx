import type { Metadata } from "next";
import { Instrument_Serif, Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";

const plusJakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-sans",
});

const instrumentSerif = Instrument_Serif({
  subsets: ["latin"],
  weight: "400",
  style: ["normal", "italic"],
  variable: "--font-serif",
});

export const metadata: Metadata = {
  title: "CareVoice OpsPilot — Grounded Clinical & Policy Assistant",
  description:
    "Hospital policy, billing, and biomedical SOP assistant with live streaming, verifiable citations, and human feedback.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${plusJakarta.variable} ${instrumentSerif.variable} h-full antialiased`}
    >
      <body className="h-full bg-[#F3ECE9] font-sans text-[15px] leading-[1.7] text-[#234E48] antialiased selection:bg-[#234E48]/15 selection:text-[#234E48]">
        {children}
      </body>
    </html>
  );
}
