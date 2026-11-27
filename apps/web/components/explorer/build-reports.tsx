"use client";

import {
  Check,
  ChevronDown,
  CircleAlert,
  GitBranch,
  ShieldCheck,
} from "lucide-react";
import {
  api,
  type Artifact,
  type BuildManifest,
  type CleanupReport,
  type ProductVerificationReport,
  type ReviewReport,
} from "@/lib/api";
import { DownloadButton } from "@/components/build/download-button";

export function BuildReports({
  manifest,
  review,
  productVerification,
  cleanupReport,
  artifacts,
}: {
  manifest: BuildManifest | null;
  review: ReviewReport | null;
  productVerification?: ProductVerificationReport | null;
  cleanupReport?: CleanupReport | null;
  artifacts: Artifact[];
}) {
  const manifestArtifact = artifacts.find(
    (row) => row.kind === "build-manifest",
  );
  const reviewArtifact = artifacts.find((row) => row.kind === "review-report");
  const verificationArtifact = artifacts.find(
    (row) => row.kind === "product-verification",
  );
  const cleanupArtifact = artifacts.find(
    (row) => row.kind === "codebase-cleanup",
  );
  const checks = [
    ["Build checks", manifest?.validation?.build_passed],
    ["Unit tests", manifest?.validation?.unit_tests_passed],
    ["Integration tests", manifest?.validation?.integration_tests_passed],
    ["End-to-end checks", manifest?.validation?.end_to_end_passed],
  ] as const;
  const verdict =
    review?.verdict === "pass"
      ? "Passed"
      : review?.verdict === "needs_changes"
        ? "Changes needed"
        : review?.verdict === "fail"
          ? "Failed"
          : "Not reported";
  return (
    <section
      className="coven-explorer-reports"
      aria-label="Build reports and attribution"
    >
      <div className="coven-explorer-section-heading">
        <div>
          <h2>A clear trail, from source to app.</h2>
          <p>
            Recorded build evidence and original attribution. Preview
            customization does not rerun these checks.
          </p>
        </div>
      </div>
      <div className="coven-report-grid">
        <section className="coven-report-panel">
          <h3>
            <ShieldCheck size={20} aria-hidden="true" />
            Validation evidence
          </h3>
          <p>Values reported by this build’s manifest.</p>
          <ul className="coven-report-checks">
            {checks.map(([label, value]) => (
              <li key={label}>
                <span>{label}</span>
                <strong
                  className={
                    value === true
                      ? "is-pass"
                      : value === false
                        ? "has-error"
                        : ""
                  }
                >
                  {value === true ? (
                    <Check size={14} aria-hidden="true" />
                  ) : value === false ? (
                    <CircleAlert size={14} aria-hidden="true" />
                  ) : null}
                  {value === true
                    ? "Passed"
                    : value === false
                      ? "Failed"
                      : "Not reported"}
                </strong>
              </li>
            ))}
          </ul>
          {manifest?.validation?.details &&
            Object.keys(manifest.validation.details).length > 0 && (
              <details className="coven-report-details">
                <summary>
                  Check details <ChevronDown size={15} aria-hidden="true" />
                </summary>
                <dl>
                  {Object.entries(manifest.validation.details).map(
                    ([name, outcome]) => (
                      <div key={name}>
                        <dt>{name}</dt>
                        <dd>{outcome}</dd>
                      </div>
                    ),
                  )}
                </dl>
              </details>
            )}
          {manifestArtifact && (
            <DownloadButton
              compact
              url={api.artifactUrl(manifestArtifact.id)}
              label="Download build manifest"
              filename="BUILD_MANIFEST.json"
            />
          )}
        </section>
        <section className="coven-report-panel">
          <h3>
            Independent review{" "}
            <span
              className={`coven-status ${review?.verdict === "pass" ? "success" : review ? "warning" : ""}`}
            >
              {verdict}
            </span>
          </h3>
          {review ? (
            <>
              <p>
                Attribution{" "}
                {review.attribution_complete ? "complete" : "incomplete"} ·
                Architecture{" "}
                {review.architecture_conformant
                  ? "conformant"
                  : "conflicts detected"}
              </p>
              {review.findings.length ? (
                <ul className="coven-review-findings">
                  {review.findings.map((finding, index) => (
                    <li key={index}>
                      <strong>
                        {finding.severity} · {finding.category}
                      </strong>
                      <p>{finding.message}</p>
                      {finding.path && <code>{finding.path}</code>}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="coven-report-clear">
                  <Check size={17} aria-hidden="true" />
                  No findings reported by this review.
                </p>
              )}
            </>
          ) : (
            <p>No independent review report is available for this build.</p>
          )}
          {reviewArtifact && (
            <DownloadButton
              compact
              url={api.artifactUrl(reviewArtifact.id)}
              label="Download review report"
              filename="review-report.json"
            />
          )}
        </section>
      </div>
      {productVerification && (
        <section
          className="coven-report-panel coven-product-verification"
          aria-labelledby="product-verification-heading"
        >
          <div className="coven-pv-header">
            <div>
              <h3 id="product-verification-heading">
                <ShieldCheck size={20} aria-hidden="true" />
                Requirements &amp; product alignment
              </h3>
              <p>{productVerification.summary}</p>
            </div>
            <div className="coven-pv-badges">
              <span
                className={`coven-status ${productVerification.satisfied ? "success" : "warning"}`}
              >
                {productVerification.satisfied ? "Aligned" : "Needs review"} ·{" "}
                {Math.round(productVerification.alignment_score * 100)}%
              </span>
              {productVerification.auto_repaired && (
                <span className="coven-status accent">Auto-corrected</span>
              )}
            </div>
          </div>
          {productVerification.repair_summary && (
            <p className="coven-pv-repair">
              <strong>Auto-fix applied:</strong>{" "}
              {productVerification.repair_summary}
            </p>
          )}
          {!!productVerification.mismatches.length && (
            <div className="coven-pv-issues">
              <strong>Mismatches flagged:</strong>
              <ul>
                {productVerification.mismatches.map((item, idx) => (
                  <li key={idx}>
                    <CircleAlert size={14} aria-hidden="true" />
                    {item}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {!!productVerification.requirements_checked.length && (
            <details className="coven-report-details" open>
              <summary>
                Requirements checked{" "}
                <span>
                  {
                    productVerification.requirements_checked.filter(
                      (r) => r.satisfied,
                    ).length
                  }
                  /{productVerification.requirements_checked.length}
                </span>
                <ChevronDown size={15} aria-hidden="true" />
              </summary>
              <ul className="coven-report-checks">
                {productVerification.requirements_checked.map((req) => (
                  <li key={req.id}>
                    <span>
                      {req.statement}
                      {req.evidence && <small>{req.evidence}</small>}
                      {!req.satisfied && req.gap && (
                        <small className="has-error">{req.gap}</small>
                      )}
                    </span>
                    <strong className={req.satisfied ? "is-pass" : "has-error"}>
                      {req.satisfied ? (
                        <Check size={14} aria-hidden="true" />
                      ) : (
                        <CircleAlert size={14} aria-hidden="true" />
                      )}
                      {req.satisfied ? "Met" : "Gap"}
                    </strong>
                  </li>
                ))}
              </ul>
            </details>
          )}
          {!!productVerification.modules_checked.length && (
            <details className="coven-report-details">
              <summary>
                Modules checked{" "}
                <span>
                  {
                    productVerification.modules_checked.filter(
                      (m) => m.represented,
                    ).length
                  }
                  /{productVerification.modules_checked.length}
                </span>
                <ChevronDown size={15} aria-hidden="true" />
              </summary>
              <ul className="coven-report-checks">
                {productVerification.modules_checked.map((mod) => (
                  <li key={mod.id}>
                    <span>
                      {mod.name}
                      {mod.evidence && <small>{mod.evidence}</small>}
                    </span>
                    <strong
                      className={mod.represented ? "is-pass" : "has-error"}
                    >
                      {mod.represented ? (
                        <Check size={14} aria-hidden="true" />
                      ) : (
                        <CircleAlert size={14} aria-hidden="true" />
                      )}
                      {mod.represented ? "Verified" : "Missing"}
                    </strong>
                  </li>
                ))}
              </ul>
            </details>
          )}
          {verificationArtifact && (
            <DownloadButton
              compact
              url={api.artifactUrl(verificationArtifact.id)}
              label="Download alignment report"
              filename="product-verification.json"
            />
          )}
        </section>
      )}
      {cleanupReport && (
        <section
          className="coven-report-panel coven-product-verification"
          aria-labelledby="cleanup-report-heading"
        >
          <div className="coven-pv-header">
            <div>
              <h3 id="cleanup-report-heading">
                <Check size={19} aria-hidden="true" />
                Codebase cleanup
              </h3>
              <p>{cleanupReport.summary}</p>
            </div>
            <div className="coven-pv-badges">
              <span className="coven-status success">
                {cleanupReport.removed_file_count} files removed ·{" "}
                {cleanupReport.pruned_reference_count} refs pruned
              </span>
            </div>
          </div>
          {!!cleanupReport.removed_files.length && (
            <details className="coven-report-details">
              <summary>
                Removed unused files{" "}
                <span>{cleanupReport.removed_files.length}</span>
                <ChevronDown size={15} aria-hidden="true" />
              </summary>
              <ul className="coven-generated-files">
                {cleanupReport.removed_files.map((filePath) => (
                  <li key={filePath}>
                    <code>{filePath}</code>
                  </li>
                ))}
              </ul>
            </details>
          )}
          {!!cleanupReport.pruned_references.length && (
            <details className="coven-report-details">
              <summary>
                Pruned stale references{" "}
                <span>{cleanupReport.pruned_references.length}</span>
                <ChevronDown size={15} aria-hidden="true" />
              </summary>
              <ul className="coven-generated-files">
                {cleanupReport.pruned_references.map((item, idx) => (
                  <li key={`${item.file}-${idx}`}>
                    <code>{item.file}</code>
                    <span>{item.reference}</span>
                    <p>{item.reason}</p>
                  </li>
                ))}
              </ul>
            </details>
          )}
          {cleanupArtifact && (
            <DownloadButton
              compact
              url={api.artifactUrl(cleanupArtifact.id)}
              label="Download cleanup report"
              filename="codebase-cleanup.json"
            />
          )}
        </section>
      )}
      {manifest && (
        <>
          <div
            className="coven-composition-summary"
            aria-label="Build composition"
          >
            <div>
              <strong>{manifest.files.length}</strong>
              <span>Extracted files</span>
            </div>
            <div>
              <strong>{manifest.generated_files?.length ?? 0}</strong>
              <span>Generated files</span>
            </div>
            <div>
              <strong>{manifest.sources.length}</strong>
              <span>Source repositories</span>
            </div>
            <div>
              <strong>
                {manifest.composition
                  ? `${Math.round(manifest.composition.extracted_to_total_ratio * 100)}%`
                  : "Not reported"}
              </strong>
              <span>Extracted line ratio</span>
            </div>
          </div>
          <section className="coven-provenance">
            <h3>
              <GitBranch size={20} aria-hidden="true" />
              Where it came from.
            </h3>
            <p>
              Copied files retain the recorded repository, commit, license, and
              content digests.
            </p>
            <details className="coven-report-details" open>
              <summary>
                Source repositories <span>{manifest.sources.length}</span>
                <ChevronDown size={15} aria-hidden="true" />
              </summary>
              {manifest.sources.length ? (
                <ul className="coven-source-repositories">
                  {manifest.sources.map((source) => (
                    <li key={source.repository}>
                      <strong>{source.repository}</strong>
                      <span>
                        {source.license || "License not reported"} ·{" "}
                        {source.extracted_paths.length} extracted files
                      </span>
                      <details>
                        <summary>Commit and paths</summary>
                        <code>{source.commit_sha}</code>
                        <ul>
                          {source.extracted_paths.map((path) => (
                            <li key={path}>
                              <code>{path}</code>
                            </li>
                          ))}
                        </ul>
                      </details>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>No source repositories are recorded.</p>
              )}
            </details>
            <details className="coven-report-details">
              <summary>
                File provenance <span>{manifest.files.length}</span>
                <ChevronDown size={15} aria-hidden="true" />
              </summary>
              {manifest.files.length ? (
                <div
                  className="coven-provenance-scroll"
                  tabIndex={0}
                  role="region"
                  aria-label="Scrollable file provenance"
                >
                  <table>
                    <caption>Original build file provenance</caption>
                    <thead>
                      <tr>
                        <th>Destination</th>
                        <th>Origin</th>
                        <th>License</th>
                        <th>Change</th>
                        <th>Commit</th>
                      </tr>
                    </thead>
                    <tbody>
                      {manifest.files.map((row, index) => (
                        <tr key={index}>
                          <th scope="row">
                            <code>{row.destination_path}</code>
                          </th>
                          <td>
                            <code>
                              {row.repository}
                              <br />
                              {row.original_path}
                            </code>
                          </td>
                          <td>{row.license_spdx || "Not reported"}</td>
                          <td>
                            {row.original_digest === row.result_digest
                              ? "Unchanged copy"
                              : "Transformed"}
                            <details>
                              <summary>Digests</summary>
                              <p>
                                Original: <code>{row.original_digest}</code>
                              </p>
                              <p>
                                Result: <code>{row.result_digest}</code>
                              </p>
                            </details>
                          </td>
                          <td>
                            <code>{row.commit_sha}</code>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p>No extracted file records are available.</p>
              )}
            </details>
            {!!manifest.generated_files?.length && (
              <details className="coven-report-details">
                <summary>
                  Generated files <span>{manifest.generated_files.length}</span>
                  <ChevronDown size={15} aria-hidden="true" />
                </summary>
                <ul className="coven-generated-files">
                  {manifest.generated_files.map((row) => (
                    <li key={row.path}>
                      <code>{row.path}</code>
                      <span>
                        {row.composition_strategy} · {row.module_id}
                      </span>
                      {row.reason && <p>{row.reason}</p>}
                    </li>
                  ))}
                </ul>
              </details>
            )}
            <p className="coven-notices-note">
              Review THIRD_PARTY_NOTICES.md in the source snapshot or workspace
              export for third-party notices.
            </p>
          </section>
        </>
      )}
    </section>
  );
}
