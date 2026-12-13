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

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.Locale;

/**
 * The infobase the on-disk build of an external data processor or report, or of an extension, runs in.
 *
 * <p>{@code 1cv8 DESIGNER /LoadExternalDataProcessorOrReportFromFiles} resolves every type the
 * object names against the configuration of the infobase it runs in. An empty throwaway infobase
 * knows only platform types, so an attribute of a reference type of the base configuration (a
 * catalog, enumeration or defined type) fails the import with an XDTO exception on the file that
 * declares it. A file infobase that carries the base configuration resolves those types; the build
 * works on a copy of its data file, so the source infobase is never opened or changed.
 *
 * <p>The call names that infobase with its {@code infobase} argument; {@link #ENV} names it for every
 * call that does not.
 */
public final class DumpInfobase {

    /** Environment variable naming the file infobase whose configuration resolves the types. */
    public static final String ENV = "EDT_BRIDGE_DUMP_INFOBASE";

    /** The single data file of a file infobase; copying it is enough to open the copy. */
    public static final String DATA_FILE = "1Cv8.1CD";

    /** How a build that resolves no types of the base configuration can be given them. */
    private static final String GIVE_INFOBASE = "Pass infobase - a file infobase that carries the base"
            + " configuration, by its name in edt_infobases or by path - or set " + ENV + " to one: the"
            + " build then runs in a copy of it";

    private DumpInfobase() {
    }

    /**
     * The infobase directory a setting points to, or {@code null} when the setting is empty.
     * Accepted forms: the directory, the path of its {@code 1Cv8.1CD}, or a file connection
     * string {@code File="<directory>";}.
     */
    public static Path directory(String setting) {
        if (setting == null || setting.isBlank()) {
            return null;
        }
        String value = setting.strip();
        if (value.regionMatches(true, 0, "File=", 0, 5)) {
            value = value.substring(5);
            int end = value.indexOf(';');
            if (end >= 0) {
                value = value.substring(0, end);
            }
            value = value.strip();
            if (value.length() >= 2 && value.startsWith("\"") && value.endsWith("\"")) {
                value = value.substring(1, value.length() - 1);
            }
            if (value.isBlank()) {
                return null;
            }
        }
        Path path = Paths.get(value);
        Path name = path.getFileName();
        if (name != null && name.toString().toLowerCase(Locale.ROOT).equals(DATA_FILE.toLowerCase(Locale.ROOT))) {
            path = path.getParent();
        }
        return path;
    }

    /**
     * Whether a value of the {@code infobase} argument names a file infobase by path - the absolute
     * path of its directory or of its {@code 1Cv8.1CD}, or {@code File="<directory>";} - rather than an
     * infobase registered in EDT by name or uuid.
     */
    public static boolean isPath(String value) {
        if (value == null || value.isBlank()) {
            return false;
        }
        String stripped = value.strip();
        if (stripped.regionMatches(true, 0, "File=", 0, 5)) {
            return true;
        }
        try {
            return Paths.get(stripped).isAbsolute();
        } catch (java.nio.file.InvalidPathException notAPath) {
            return false;
        }
    }

    /** {@code null} when the directory holds an infobase data file, otherwise why it cannot be used. */
    public static String unusable(Path directory) {
        return unusable(directory, ENV);
    }

    /**
     * {@code null} when the directory holds an infobase data file, otherwise why it cannot be used;
     * {@code source} names where the directory came from.
     */
    public static String unusable(Path directory, String source) {
        if (directory == null) {
            return source + " is empty";
        }
        if (!Files.isRegularFile(directory.resolve(DATA_FILE))) {
            return source + " points to " + directory + ", which has no " + DATA_FILE;
        }
        return null;
    }

    /**
     * Whether a build log reports the XDTO read failure the platform raises on a type it cannot
     * resolve. Both spellings come from the platform resources ({@code backend_root.res} and
     * {@code backend_ru.res}).
     */
    public static boolean isXdtoReadFailure(String log) {
        return log != null
                && (log.contains("XDTO exception while reading file")
                        || log.contains("Исключение XDTO произошло при чтении файла"));
    }

    /**
     * The explanation to append to a failed build, or {@code null} when there is nothing to add.
     * A failure on a template file points at the template itself: its XML does not match the
     * platform format, which a data composition schema written by hand easily does, and EDT does not
     * check that. Any other file failing in an empty infobase points at the types of the base
     * configuration that such an infobase does not know. With a configured infobase the types were
     * resolvable, so only the template case has something to add.
     */
    public static String hint(String log, boolean emptyInfobase) {
        if (!isXdtoReadFailure(log)) {
            return null;
        }
        boolean template = TEMPLATE_FILE.matcher(log).find();
        String types = "the build ran in an empty infobase, which knows no types of the base configuration;"
                + " an attribute of a catalog, enumeration or defined type of that configuration fails"
                + " the import with this XDTO exception. " + GIVE_INFOBASE;
        String schema = "the failing file is a template, and its XML does not match the platform format:"
                + " an unknown element, type or element order in a data composition schema is the usual"
                + " cause, and EDT validation does not report it. Compare the schema with edt_read_dcs"
                + " of one that edt_add_template created";
        if (template) {
            return emptyInfobase ? schema + "; if the schema uses types of the base configuration, " + types : schema;
        }
        return emptyInfobase ? types : null;
    }

    /**
     * Messages ibcmd gives when an extension needs its base configuration to be imported: a borrowed
     * form excludes a standard command (Post, Write) of its main attribute, or an adopted object names
     * a type of the base configuration. The texts are those of the platform resources
     * ({@code mngbase_ru.res}, {@code backend_ru.res}).
     */
    private static final List<String> EXTENSION_NEEDS_BASE =
            List.of("Неверное имя команды элемента формы", "Неизвестное имя типа");

    /**
     * The explanation to append to a failed extension build, or {@code null} when there is nothing to
     * add: an extension imported into an infobase without its base configuration cannot resolve what
     * it takes from that configuration.
     */
    public static String extensionHint(String output, boolean emptyInfobase) {
        if (!emptyInfobase || output == null || EXTENSION_NEEDS_BASE.stream().noneMatch(output::contains)) {
            return null;
        }
        return "the build ran in an empty infobase without the base configuration, so ibcmd cannot resolve"
                + " what the extension takes from it: the standard commands of a borrowed form, such as Post"
                + " or Write that the form excludes, and the types of the base configuration. " + GIVE_INFOBASE;
    }

    private static final java.util.regex.Pattern TEMPLATE_FILE =
            java.util.regex.Pattern.compile("[\\\\/]Templates[\\\\/][^\\\\/]+[\\\\/]Ext[\\\\/]Template\\.xml");
}
