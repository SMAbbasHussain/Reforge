"use client";

import { Ghost, Sparkles } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";

export function CovenArt() {
  const reducedMotion = useReducedMotion();
  return (
    <div className="coven-art" aria-hidden="true">
      <div className="coven-art-arch">
        <div className="coven-art-moon" />
        <motion.div
          className="coven-art-orbit"
          animate={reducedMotion ? undefined : { rotate: 360 }}
          transition={{ duration: 70, repeat: Infinity, ease: "linear" }}
        >
          <span />
          <span />
        </motion.div>
        <div className="coven-art-rule" />
        <Sparkles className="coven-art-spark first" />
        <Sparkles className="coven-art-spark second" />
        <Ghost className="coven-art-ghost" strokeWidth={1} />
        <span className="coven-art-caption">Idea to possibility</span>
      </div>
    </div>
  );
}
