/** @type {import('next').NextConfig} */
const nextConfig = {
  eslint: { ignoreDuringBuilds: true }, // ESLint is not installed; type errors do fail the build
  images: { unoptimized: true },
  // Import only the icons in use, which also speeds up development builds.
  experimental: { optimizePackageImports: ["lucide-react"] },
}

export default nextConfig
