import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        meridian: {
          blue: "#1B4FD8",
          "blue-dark": "#1340B0",
          "blue-light": "#EEF2FF",
        },
      },
    },
  },
  plugins: [],
};

export default config;
