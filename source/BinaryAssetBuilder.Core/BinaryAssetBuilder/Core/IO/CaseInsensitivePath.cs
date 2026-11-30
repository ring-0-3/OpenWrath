using System;
using System.Collections.Generic;
using System.IO;

namespace BinaryAssetBuilder.Core.IO
{
    // The tool lowercases paths (a Windows, case-insensitive-filesystem assumption). On a
    // case-sensitive filesystem (Linux) those lowercased paths don't match the real mixed-case
    // files, so the loader silently fell back to an empty document. This resolves a path to its
    // real on-disk casing by walking it component-by-component. Returns the input unchanged if
    // it already exists or no match is found (caller handles the miss as before).
    public static class CaseInsensitivePath
    {
        public static string Resolve(string path)
        {
            if (string.IsNullOrEmpty(path) || File.Exists(path) || Directory.Exists(path))
            {
                return path;
            }
            string full;
            try { full = Path.GetFullPath(path); }
            catch { return path; }
            string root = Path.GetPathRoot(full);
            if (string.IsNullOrEmpty(root) || !Directory.Exists(root))
            {
                return path;
            }
            string[] parts = full.Substring(root.Length)
                .Split(new[] { Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar }, StringSplitOptions.RemoveEmptyEntries);
            return Walk(root, parts, 0) ?? path;
        }

        // Depth-first over every case-variant of each segment, backtracking on a dead end. A greedy
        // walk is wrong whenever two directories differ only by case: e.g. ~/openwrath (the repo) and
        // ~/OpenWrath (the projects dir) — the lowercased ~/openwrath/projects/... would commit to the
        // repo and then miss. Candidate order is deterministic: the exact-case entry first, then the
        // other case-insensitive matches in ordinal order. Returns null if no variant resolves fully.
        private static string Walk(string current, string[] parts, int index)
        {
            if (index == parts.Length)
            {
                return current;
            }
            string part = parts[index];
            bool last = index == parts.Length - 1;
            var candidates = new List<string>();
            string exact = Path.Combine(current, part);
            if (Directory.Exists(exact) || (last && File.Exists(exact)))
            {
                candidates.Add(exact);
            }
            try
            {
                var others = new List<string>();
                foreach (string entry in Directory.EnumerateFileSystemEntries(current))
                {
                    string name = Path.GetFileName(entry);
                    if (!string.Equals(name, part, StringComparison.Ordinal)
                        && string.Equals(name, part, StringComparison.OrdinalIgnoreCase)
                        && (last || Directory.Exists(entry)))
                    {
                        others.Add(entry);
                    }
                }
                others.Sort(StringComparer.Ordinal);
                candidates.AddRange(others);
            }
            catch
            {
                // unreadable directory: only the exact candidate (if any) remains
            }
            foreach (string candidate in candidates)
            {
                string resolved = Walk(candidate, parts, index + 1);
                if (resolved != null)
                {
                    return resolved;
                }
            }
            return null;
        }
    }
}
