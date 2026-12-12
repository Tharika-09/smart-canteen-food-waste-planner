/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: { extend: { colors: { leaf: { 50: "#edf7f1", 500: "#16765b", 600: "#11664d" } } } },
  plugins: [],
};
