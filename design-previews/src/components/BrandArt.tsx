import { motion, useReducedMotion } from "motion/react";
import { Ghost, Blocks, Orbit, Sparkles } from "lucide-react";
import type { Theme } from "../data";

export function BrandArt({
  theme,
  compact = false,
}: {
  theme: Theme;
  compact?: boolean;
}) {
  const reduced = useReducedMotion();
  return (
    <div
      className={`brand-art art-${theme} ${compact ? "compact" : ""}`}
      aria-hidden="true"
    >
      {theme === "coven" ? (
        <>
          <div className="coven-arch">
            <div className="moon-disc" />
            <motion.div
              className="orbit-track"
              animate={reduced ? undefined : { rotate: 360 }}
              transition={{ duration: 70, repeat: Infinity, ease: "linear" }}
            >
              <span />
              <span />
            </motion.div>
            <div className="arch-rule" />
            <Sparkles className="art-spark one" />
            <Sparkles className="art-spark two" />
            <Ghost className="coven-ghost" strokeWidth={1} />
            <span className="art-coordinate">IDEA → POSSIBILITY</span>
          </div>
        </>
      ) : theme === "ion" ? (
        <div className="ion-composition">
          <div className="ion-line line-a" />
          <div className="ion-line line-b" />
          <div className="ion-line line-c" />
          {["idea", "source", "build"].map((label, i) => (
            <motion.div
              key={label}
              className={`ion-node node-${i}`}
              animate={reduced ? undefined : { y: [0, i % 2 ? 5 : -5, 0] }}
              transition={{
                duration: 5 + i,
                repeat: Infinity,
                ease: "easeInOut",
              }}
            >
              {i === 0 ? <Sparkles /> : i === 1 ? <Blocks /> : <Orbit />}
              <span>{label}</span>
            </motion.div>
          ))}
          <div className="ion-center">
            <Blocks size={42} strokeWidth={1.3} />
          </div>
          <span className="art-coordinate">ONE CONNECTED APPLICATION</span>
        </div>
      ) : (
        <div className="atelier-composition">
          <motion.div
            className="paper-sheet sheet-a"
            animate={reduced ? undefined : { rotate: [-9, -7, -9] }}
            transition={{ duration: 8, repeat: Infinity }}
          >
            <div className="sheet-mark" />
            <div className="sheet-line" />
            <div className="sheet-line short" />
          </motion.div>
          <div className="paper-sheet sheet-b">
            <Blocks size={44} strokeWidth={1} />
            <span>
              an idea,
              <br />
              <em>made real.</em>
            </span>
          </div>
          <div className="atelier-seal">
            <Sparkles size={19} />
          </div>
          <span className="art-coordinate">A WORK IN THE MAKING</span>
        </div>
      )}
    </div>
  );
}
