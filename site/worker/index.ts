/**
 * The Worker's entry point. Cloudflare's runtime treats every named export of this module as an
 * entry point and refuses anything else, so it exports only the handler; the gate's logic and its
 * helpers live in ./gate.ts.
 */
export { default } from './gate'
