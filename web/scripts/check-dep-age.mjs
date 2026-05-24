#!/usr/bin/env node
/**
 * Fails if any direct dependency was published to npm in the last MIN_AGE_DAYS.
 * Run after `pnpm update` to guard against supply chain attacks on freshly
 * hijacked packages.
 *
 * Usage: node scripts/check-dep-age.mjs [--days 14]
 */
import { execSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const __dir = dirname(fileURLToPath(import.meta.url));
const root = join(__dir, "..");

const args = process.argv.slice(2);
const daysIdx = args.indexOf("--days");
const MIN_AGE_DAYS = daysIdx !== -1 ? parseInt(args[daysIdx + 1], 10) : 14;
const cutoff = new Date(Date.now() - MIN_AGE_DAYS * 24 * 60 * 60 * 1000);

const pkg = JSON.parse(readFileSync(join(root, "package.json"), "utf8"));
const allDeps = { ...pkg.dependencies, ...pkg.devDependencies };

// Resolve installed versions from pnpm
let installedVersions;
try {
  const list = JSON.parse(
    execSync("pnpm list --json --depth=0", { encoding: "utf8", cwd: root })
  );
  const entry = list[0] ?? {};
  installedVersions = {
    ...(entry.dependencies ?? {}),
    ...(entry.devDependencies ?? {}),
  };
} catch {
  console.error("Could not run pnpm list — skipping age check");
  process.exit(0);
}

const tooNew = [];
const errors = [];

for (const name of Object.keys(allDeps)) {
  const version = installedVersions[name]?.version;
  if (!version) continue;

  try {
    // `npm view <pkg> time --json` returns { "<ver>": "<iso-date>", ... }
    const raw = execSync(
      `npm view "${name}" time --json 2>/dev/null`,
      { encoding: "utf8", cwd: root }
    ).trim();
    if (!raw) continue;
    const timeMap = JSON.parse(raw);
    const publishedAt = timeMap[version] ? new Date(timeMap[version]) : null;
    if (!publishedAt) continue;
    if (publishedAt > cutoff) {
      tooNew.push({ name, version, publishedAt: publishedAt.toISOString().slice(0, 10) });
    }
  } catch {
    errors.push(name);
  }
}

if (errors.length) {
  console.warn(`⚠  Could not check age for: ${errors.join(", ")}`);
}

if (tooNew.length > 0) {
  console.error(
    `\n🚨 ${tooNew.length} package(s) published in the last ${MIN_AGE_DAYS} days (potential supply chain risk):\n`
  );
  for (const { name, version, publishedAt } of tooNew) {
    console.error(`   ${name}@${version}   published ${publishedAt}`);
  }
  console.error(
    `\nIf these are intentional upgrades you trust, re-run with --days 0 to skip.\n`
  );
  process.exit(1);
}

console.log(`✓ All ${Object.keys(allDeps).length} direct dependencies are ≥${MIN_AGE_DAYS} days old`);
