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
import java.util.List;
import java.util.function.Function;
import java.util.function.Supplier;

/**
 * The line break a module's text is written with.
 *
 * <p>A module that already has lines keeps its own break. A new module file, or an empty one, has
 * none to go by, and writing {@code \n} there left a module with {@code \n} among metadata files
 * EDT had written with {@code \r\n}. Such a module takes the break of its owner's metadata instead:
 * the {@code Form.form} beside a form module, the {@code .mdo} named after the folder of an object
 * module, of a common module or of the configuration, found by walking up from the module's folder.
 * Those files are written by EDT itself or checked out with the project, so they show how this
 * project's files end their lines. When none of them has a line break, the caller's fallback
 * decides, which in EDT is the line delimiter its preferences give new files of the project.
 */
public final class ModuleLineEnding {

    public static final String CRLF = "\r\n";
    public static final String LF = "\n";

    /** How far above the module's folder the walk looks: a command module sits two levels down. */
    private static final int MAX_LEVELS = 4;

    private ModuleLineEnding() {
    }

    /** {@code \r\n} when the text has it anywhere, {@code \n} for bare line feeds, {@code null} without breaks. */
    public static String of(CharSequence text) {
        if (text == null) {
            return null;
        }
        String value = text.toString();
        if (value.contains(CRLF)) {
            return CRLF;
        }
        return value.indexOf('\n') >= 0 ? LF : null;
    }

    /** The first line break in the bytes of a UTF-8 file, or {@code null} without one. */
    public static String of(byte[] head) {
        if (head == null) {
            return null;
        }
        for (int i = 0; i < head.length; i++) {
            if (head[i] == '\n') {
                return i > 0 && head[i - 1] == '\r' ? CRLF : LF;
            }
        }
        return null;
    }

    /**
     * Project-relative files whose line breaks a module without breaks follows, nearest first: in the
     * module's folder and each folder above it, the {@code Form.form} there and the {@code .mdo} named
     * after that folder. The walk stops below the {@code src} folder or the project root.
     *
     * @param modulePath project-relative module path, e.g. {@code src/Catalogs/Items/ObjectModule.bsl}
     */
    public static List<String> evidence(String modulePath) {
        List<String> files = new ArrayList<>();
        if (modulePath == null || modulePath.isBlank()) {
            return files;
        }
        String folder = parent(modulePath.replace('\\', '/'));
        for (int level = 0; folder != null && level <= MAX_LEVELS; level++) {
            String name = folder.substring(folder.lastIndexOf('/') + 1);
            if (name.isEmpty() || name.equals("src")) {
                break;
            }
            files.add(folder + "/Form.form");
            files.add(folder + "/" + name + ".mdo");
            folder = parent(folder);
        }
        return files;
    }

    /**
     * The line break to write a module with.
     *
     * @param moduleText the module's current text, empty for a file that does not exist yet
     * @param modulePath project-relative module path
     * @param head       the first bytes of a project-relative file, or {@code null} when it is absent
     * @param fallback   the break for a project whose files show none
     */
    public static String choose(String moduleText, String modulePath, Function<String, byte[]> head,
            Supplier<String> fallback) {
        String own = of(moduleText);
        if (own != null) {
            return own;
        }
        for (String file : evidence(modulePath)) {
            String found = of(head.apply(file));
            if (found != null) {
                return found;
            }
        }
        String chosen = fallback == null ? null : fallback.get();
        return CRLF.equals(chosen) ? CRLF : LF;
    }

    private static String parent(String path) {
        int slash = path.lastIndexOf('/');
        return slash <= 0 ? null : path.substring(0, slash);
    }
}
