/*
 * edt-bridge - a 1C:EDT bridge that exposes the live EDT model over MCP.
 * Copyright 2026 edt-bridge contributors.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
package io.github.keyfire.edtbridge.core;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/**
 * Static check (SU151) for temporary tables created in a query or query batch via
 * {@code ПОМЕСТИТЬ}/{@code INTO} without an {@code ИНДЕКСИРОВАТЬ ПО}/{@code INDEX BY} clause.
 *
 * <p>Reported as a WARNING on any single-line, multi-line, single-query, or batch query so
 * unindexed temporary tables are flagged early inside {@code edt_validate_query}. Free of
 * EDT/Eclipse types so it is unit-tested under plain JDK.
 */
public final class TempTableIndexing {

    public static final String CODE = "SU151";

    public static final class Problem {
        public final String table;
        public final int query;
        public final int line;
        public final int column;
        public final int offset;
        public final int length;
        public final String code;
        public final String message;

        Problem(String table, int query, int line, int column, int offset, int length, String message) {
            this.table = table;
            this.query = query;
            this.line = line;
            this.column = column;
            this.offset = offset;
            this.length = length;
            this.code = CODE;
            this.message = message;
        }
    }

    private enum Kind { WORD, STRING, NUMBER, PUNCT }

    private record Token(Kind kind, String text, int offset) {
        boolean is(char c) {
            return kind == Kind.PUNCT && text.charAt(0) == c;
        }

        boolean word(Set<String> words) {
            return kind == Kind.WORD && words.contains(text.toLowerCase(Locale.ROOT));
        }
    }

    private record CreatedTable(String name, int queryIndex, Token token, boolean indexed) { }

    private static final Set<String> PUT = Set.of("поместить", "into");
    private static final Set<String> INDEX = Set.of("индексировать", "index");
    private static final Set<String> BY = Set.of("по", "by");
    private static final Set<String> JOIN = Set.of("соединение", "join");
    private static final Set<String> DROP = Set.of("уничтожить", "drop");

    private TempTableIndexing() {
    }

    /** Return SU151 warnings for any temporary table created with ПОМЕСТИТЬ/INTO without ИНДЕКСИРОВАТЬ ПО/INDEX BY. */
    public static List<Problem> check(String query) {
        List<Problem> out = new ArrayList<>();
        if (query == null || query.isBlank()) {
            return out;
        }
        List<List<Token>> batches = splitBatches(tokenize(query));
        Map<String, CreatedTable> unindexedByName = new LinkedHashMap<>();
        Map<String, Integer> firstJoinQuery = new LinkedHashMap<>();

        for (int b = 0; b < batches.size(); b++) {
            List<Token> tokens = batches.get(b);
            int queryNum = b + 1;

            // Track whether a previously created unindexed temp table is joined later (for richer message).
            for (int i = 0; i < tokens.size(); i++) {
                if (tokens.get(i).word(JOIN) && i + 1 < tokens.size()) {
                    Token next = tokens.get(i + 1);
                    if (next.kind == Kind.WORD) {
                        boolean hasDot = i + 2 < tokens.size() && tokens.get(i + 2).is('.');
                        if (!hasDot) {
                            String key = next.text.toLowerCase(Locale.ROOT);
                            if (unindexedByName.containsKey(key)) {
                                firstJoinQuery.putIfAbsent(key, queryNum);
                            }
                        }
                    }
                }
            }

            // Record DROP and ПОМЕСТИТЬ/INTO in this batch item (at top-level paren depth).
            int depth = 0;
            for (int i = 0; i < tokens.size(); i++) {
                Token t = tokens.get(i);
                if (t.is('(')) {
                    depth++;
                    continue;
                }
                if (t.is(')')) {
                    if (depth > 0) depth--;
                    continue;
                }
                if (depth != 0) {
                    continue;
                }
                if (t.word(DROP) && i + 1 < tokens.size() && tokens.get(i + 1).kind == Kind.WORD) {
                    String droppedKey = tokens.get(i + 1).text.toLowerCase(Locale.ROOT);
                    CreatedTable prev = unindexedByName.remove(droppedKey);
                    if (prev != null) {
                        out.add(toProblem(query, prev, firstJoinQuery.remove(droppedKey)));
                    }
                } else if (t.word(PUT) && i + 1 < tokens.size() && tokens.get(i + 1).kind == Kind.WORD) {
                    Token nameTok = tokens.get(i + 1);
                    boolean indexed = hasIndexBy(tokens, i + 2);
                    if (!indexed) {
                        String key = nameTok.text.toLowerCase(Locale.ROOT);
                        CreatedTable prev = unindexedByName.put(key, new CreatedTable(nameTok.text, queryNum, nameTok, false));
                        if (prev != null) {
                            out.add(toProblem(query, prev, firstJoinQuery.remove(key)));
                        }
                    }
                }
            }
        }
        for (Map.Entry<String, CreatedTable> entry : unindexedByName.entrySet()) {
            out.add(toProblem(query, entry.getValue(), firstJoinQuery.get(entry.getKey())));
        }
        return out;
    }

    private static Problem toProblem(String query, CreatedTable ct, Integer joinedInQuery) {
        int[] pos = lineAndColumn(query, ct.token.offset);
        String msg = joinedInQuery != null
                ? "Temporary table \"" + ct.name + "\" created in query " + ct.queryIndex
                        + " without ИНДЕКСИРОВАТЬ ПО / INDEX BY is used in JOIN in query " + joinedInQuery
                        + "; add ИНДЕКСИРОВАТЬ ПО on the join key(s) (SU151)"
                : "Temporary table \"" + ct.name + "\" created in query " + ct.queryIndex
                        + " without ИНДЕКСИРОВАТЬ ПО / INDEX BY; add ИНДЕКСИРОВАТЬ ПО on key field(s) "
                        + "used for joins or filtering (SU151)";
        return new Problem(ct.name, ct.queryIndex, pos[0], pos[1],
                ct.token.offset, ct.token.text.length(), msg);
    }

    private static boolean hasIndexBy(List<Token> tokens, int from) {
        for (int i = from; i + 1 < tokens.size(); i++) {
            if (tokens.get(i).word(INDEX) && tokens.get(i + 1).word(BY)) {
                return true;
            }
        }
        return false;
    }

    private static List<List<Token>> splitBatches(List<Token> tokens) {
        List<List<Token>> batches = new ArrayList<>();
        List<Token> current = new ArrayList<>();
        int depth = 0;
        for (Token t : tokens) {
            if (t.is('(')) {
                depth++;
                current.add(t);
            } else if (t.is(')')) {
                if (depth > 0) depth--;
                current.add(t);
            } else if (depth == 0 && t.is(';')) {
                if (!current.isEmpty()) {
                    batches.add(current);
                    current = new ArrayList<>();
                }
            } else {
                current.add(t);
            }
        }
        if (!current.isEmpty()) {
            batches.add(current);
        }
        return batches;
    }

    private static List<Token> tokenize(String s) {
        List<Token> out = new ArrayList<>();
        int n = s.length();
        int i = 0;
        while (i < n) {
            char c = s.charAt(i);
            if (Character.isWhitespace(c)) {
                i++;
                continue;
            }
            if (c == '/' && i + 1 < n && s.charAt(i + 1) == '/') {
                while (i < n && s.charAt(i) != '\n') i++;
                continue;
            }
            if (c == '"') {
                int start = i++;
                while (i < n) {
                    if (s.charAt(i) == '"') {
                        if (i + 1 < n && s.charAt(i + 1) == '"') {
                            i += 2;
                            continue;
                        }
                        i++;
                        break;
                    }
                    i++;
                }
                out.add(new Token(Kind.STRING, s.substring(start, i), start));
                continue;
            }
            if (Character.isLetter(c) || c == '_') {
                int start = i++;
                while (i < n && (Character.isLetterOrDigit(s.charAt(i)) || s.charAt(i) == '_')) i++;
                out.add(new Token(Kind.WORD, s.substring(start, i), start));
                continue;
            }
            if (Character.isDigit(c)) {
                int start = i++;
                while (i < n && (Character.isDigit(s.charAt(i)) || s.charAt(i) == '.')) i++;
                out.add(new Token(Kind.NUMBER, s.substring(start, i), start));
                continue;
            }
            out.add(new Token(Kind.PUNCT, String.valueOf(c), i));
            i++;
        }
        return out;
    }

    private static int[] lineAndColumn(String text, int offset) {
        int line = 1;
        int col = 1;
        for (int i = 0; i < offset && i < text.length(); i++) {
            if (text.charAt(i) == '\n') {
                line++;
                col = 1;
            } else {
                col++;
            }
        }
        return new int[] {line, col};
    }
}
