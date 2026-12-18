import type { MetadataRoute } from "next";

/* Makes the tool installable: "Add to Home Screen" opens it full screen with its own icon. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "SEO Report Generator",
    short_name: "SEO Report",
    description: "Bi-weekly SEO report for the CS team",
    start_url: "/",
    display: "standalone",
    background_color: "#f5f5f5",
    theme_color: "#061528",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icons/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
