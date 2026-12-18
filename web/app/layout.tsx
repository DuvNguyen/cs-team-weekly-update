import type { Metadata, Viewport } from "next";
import { Be_Vietnam_Pro, Space_Grotesk } from "next/font/google";
import { AppShell } from "./components/shell/app-shell";
import "./globals.css";

// Saigon Digital: Space Grotesk for display, Be Vietnam Pro for body (full Vietnamese support).
const display = Space_Grotesk({
  variable: "--font-space-grotesk",
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500", "600", "700"],
});

const body = Be_Vietnam_Pro({
  variable: "--font-be-vietnam",
  subsets: ["latin", "vietnamese"],
  weight: ["300", "400", "500", "600", "700", "800"],
});

export const metadata: Metadata = {
  title: "SEO Report Generator",
  description: "Bi-weekly SEO report for the CS team",
  icons: { icon: "/brand/logo-symbol-blue.svg", apple: "/icons/apple-touch-icon.png" },
  appleWebApp: { capable: true, title: "SEO Report", statusBarStyle: "black-translucent" },
};

/* viewportFit "cover" lets the header paint behind the phone's status bar; the safe-area padding keeps text clear of it. */
export const viewport: Viewport = { themeColor: "#061528", viewportFit: "cover" };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${display.variable} ${body.variable} antialiased`} suppressHydrationWarning>
      <body className="flex min-h-[100dvh] flex-col" suppressHydrationWarning>
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
