import { Boxes, ClipboardCheck, Cpu, FileDown, FlaskConical, LayoutDashboard, Lightbulb, MessageSquareWarning, ScrollText, ShieldCheck, Siren, Upload, Wand2 } from "lucide-react";

export const NAV = [
  ["/", "Overview", LayoutDashboard], ["/logs", "Log Explorer", ScrollText], ["/clusters", "Cluster Explorer", Boxes], ["/anomalies", "Anomaly Center", Siren], ["/solve", "AI Analyse & Solve", Wand2],
  ["/insights", "Root-Cause Insights", Lightbulb], ["/incidents", "Incident Intake", MessageSquareWarning], ["/actions", "Remediation Actions", ClipboardCheck],
  ["/models", "Models & Budget", Cpu], ["/audit", "Audit Trail", ShieldCheck], ["/evaluation", "Model Evaluation", FlaskConical], ["/upload", "Upload & Analysis", Upload], ["/reports", "Reports", FileDown],
] as const;
