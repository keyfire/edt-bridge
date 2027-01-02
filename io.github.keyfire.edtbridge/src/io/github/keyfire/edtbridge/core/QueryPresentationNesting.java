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

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/**
 * Static check for invalid nesting of {@code ПРЕДСТАВЛЕНИЕ(...)} / {@code PRESENTATION(...)} inside
 * another 1C Query Language function (such as {@code ВЫРАЗИТЬ}/{@code CAST}, {@code ПОДСТРОКА}/
 * {@code SUBSTRING}, {@code ЛЕВ}/{@code LEFT}, {@code ПРАВ}/{@code RIGHT}, {@code ЕСТЬNULL}/
 * {@code ISNULL}, aggregates, etc.).
 *
 * <p>EDT's QL validator accepts some nested {@code ПРЕДСТАВЛЕНИЕ(...)} expressions that crash the
 * 1C platform at runtime when a form or query opens (e.g. {@code Несовместимые типы "ВЫРАЗИТЬ"} or
 * {@code Неверные параметры "ПОДСТРОКА"}). Free of EDT/Eclipse types so it is unit-tested under
 * plain JDK.
 */
public final class QueryPresentationNesting {

    public static final String CODE = "edt-bridge.presentation-nested-in-function";

    public static final class Problem {
        public final String outerFunction;
        public final String innerCall;
        public final int line;
        public final int column;
        public final int offset;
        public final int length;
        public final String code;
        public final String message;

        Problem(String outerFunction, String innerCall, int line, int column, int offset, int length,
                String message) {
            this.outerFunction = outerFunction;
            this.innerCall = innerCall;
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
    }

    private record ParenFrame(String outerFunction, boolean subqueryBoundary) { }

    private static final Set<String> PRESENTATION = Set.of("представление", "presentation");

    /** Query language keywords that may precede '(' without being a function call. */
    private static final Set<String> NON_FUNCTION_KEYWORDS = Set.of(
            "выбрать", "select", "из", "from", "соединение", "join", "где", "where",
            "и", "and", "или", "or", "не", "not", "в", "in", "иерархии", "hierarchy",
            "выбор", "case", "когда", "when", "тогда", "then", "иначе", "else", "конец", "end",
            "как", "as", "по", "on", "by", "имеющие", "having", "между", "between",
            "подобно", "like", "есть", "is", "объединить", "union", "все", "all",
            "поместить", "into", "различные", "distinct", "первые", "top", "разрешенные", "allowed",
            "упорядочить", "order", "сгруппировать", "group", "итоги", "totals",
            "строка", "string", "число", "number");

    private static final Set<String> SUBQUERY_START = Set.of("выбрать", "select");

    private QueryPresentationNesting() {
    }

    /** Return every nested ПРЕДСТАВЛЕНИЕ(...) / PRESENTATION(...) inside an enclosing QL function. */
    public static List<Problem> check(String query) {
        List<Problem> out = new ArrayList<>();
        if (query == null || query.isBlank()) {
            return out;
        }
        List<Token> tokens = tokenize(query);
        Deque<ParenFrame> stack = new ArrayDeque<>();
        for (int i = 0; i < tokens.size(); i++) {
            Token t = tokens.get(i);
            if (t.is('(')) {
                boolean isSubquery = i + 1 < tokens.size()
                        && tokens.get(i + 1).kind == Kind.WORD
                        && SUBQUERY_START.contains(tokens.get(i + 1).text.toLowerCase(Locale.ROOT));
                String func = null;
                if (!isSubquery && i > 0 && tokens.get(i - 1).kind == Kind.WORD) {
                    Token prev = tokens.get(i - 1);
                    String lower = prev.text.toLowerCase(Locale.ROOT);
                    // Exclude dotted virtual table calls (e.g. РегистрНакопления.Остатки(...)).
                    boolean afterDot = i >= 2 && tokens.get(i - 2).is('.');
                    if (!afterDot && !NON_FUNCTION_KEYWORDS.contains(lower)) {
                        if (PRESENTATION.contains(lower)) {
                            String outer = enclosingFunction(stack);
                            if (outer != null) {
                                int[] pos = lineAndColumn(query, prev.offset);
                                String msg = prev.text + "(...) cannot be nested inside " + outer + "(...): "
                                        + "1C:Enterprise fails at runtime when opening the form or running the query "
                                        + "(e.g. Несовместимые типы \"ВЫРАЗИТЬ\" / Неверные параметры \"ПОДСТРОКА\"). "
                                        + "Use ПРЕДСТАВЛЕНИЕ/PRESENTATION only as a standalone select expression or "
                                        + "direct ВЫБОР/CASE branch; to bypass functional-option field hiding, use "
                                        + "ЛЕВОЕ СОЕДИНЕНИЕ (LEFT JOIN) with an accessible field in a ВЫБОР/CASE branch.";
                                out.add(new Problem(outer, prev.text, pos[0], pos[1], prev.offset, prev.text.length(), msg));
                            }
                        }
                        func = prev.text;
                    }
                }
                stack.push(new ParenFrame(func, isSubquery));
            } else if (t.is(')')) {
                if (!stack.isEmpty()) {
                    stack.pop();
                }
            }
        }
        return out;
    }

    private static String enclosingFunction(Deque<ParenFrame> stack) {
        for (ParenFrame frame : stack) {
            if (frame.subqueryBoundary()) {
                return null;
            }
            if (frame.outerFunction() != null) {
                return frame.outerFunction();
            }
        }
        return null;
    }

    private static List<Token> tokenize(String text) {
        List<Token> out = new ArrayList<>();
        int n = text.length();
        int i = 0;
        while (i < n) {
            char c = text.charAt(i);
            if (Character.isWhitespace(c)) {
                i++;
            } else if (c == '/' && i + 1 < n && text.charAt(i + 1) == '/') {
                while (i < n && text.charAt(i) != '\n') {
                    i++;
                }
            } else if (c == '"') {
                int start = i++;
                while (i < n) {
                    if (text.charAt(i) == '"') {
                        if (i + 1 < n && text.charAt(i + 1) == '"') {
                            i += 2;
                            continue;
                        }
                        break;
                    }
                    i++;
                }
                i = Math.min(i + 1, n);
                out.add(new Token(Kind.STRING, text.substring(start, i), start));
            } else if (Character.isLetter(c) || c == '_') {
                int start = i;
                while (i < n && (Character.isLetterOrDigit(text.charAt(i)) || text.charAt(i) == '_')) {
                    i++;
                }
                out.add(new Token(Kind.WORD, text.substring(start, i), start));
            } else if (Character.isDigit(c)) {
                int start = i;
                while (i < n && (Character.isDigit(text.charAt(i)) || text.charAt(i) == '.')) {
                    i++;
                }
                out.add(new Token(Kind.NUMBER, text.substring(start, i), start));
            } else {
                out.add(new Token(Kind.PUNCT, String.valueOf(c), i));
                i++;
            }
        }
        return out;
    }

    private static int[] lineAndColumn(String text, int offset) {
        int line = 1;
        int column = 1;
        for (int i = 0; i < offset && i < text.length(); i++) {
            if (text.charAt(i) == '\n') {
                line++;
                column = 1;
            } else {
                column++;
            }
        }
        return new int[] {line, column};
    }
}
