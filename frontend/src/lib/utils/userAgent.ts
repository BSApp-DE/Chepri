export interface ParsedUA {
	browser: string | null;
	os: string | null;
}

const BROWSERS: [RegExp, string][] = [
	[/Edg(?:e|A|iOS)?\//, 'Edge'],
	[/OPR\/|Opera/, 'Opera'],
	[/Firefox\/|FxiOS\//, 'Firefox'],
	[/Chrome\/|CriOS\//, 'Chrome'],
	[/Safari\//, 'Safari']
];
const SYSTEMS: [RegExp, string][] = [
	[/Windows/, 'Windows'],
	[/Android/, 'Android'],
	[/iPhone|iPad|iPod/, 'iOS'],
	[/Mac OS X|Macintosh/, 'macOS'],
	[/CrOS/, 'ChromeOS'],
	[/Linux/, 'Linux']
];

/** Coarse browser/OS detection for display only (never used for security decisions). */
export function parseUserAgent(ua: string): ParsedUA {
	return {
		browser: BROWSERS.find(([re]) => re.test(ua))?.[1] ?? null,
		os: SYSTEMS.find(([re]) => re.test(ua))?.[1] ?? null
	};
}
