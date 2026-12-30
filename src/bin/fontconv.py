#!/usr/bin/env python
# -*- coding: utf-8 -*-
# =============================================================================
#  fontconv · 字体格式识别 / 转换 / 信息读取
#  只依赖随包内置的 fontTools（app/vendor），不需要系统装 pip 包
#  子命令：
#    list <dir>                     逐行输出 name \t family \t size \t mtime \t zh \t style
#    conv <src> <outdir> <origname> 把 src 转成「Office文档」能认的 sfnt（ttf/otf），
#                                   每成功一个字体打印一行：
#                                   OK \t 文件名 \t 族名 \t 字重样式 \t 中文
#                                   整体失败打印 ERR \t 原因
# =============================================================================
from __future__ import print_function
import os
import re
import sys
import time

CJK_PROBE = u'\u7684\u4e00\u662f\u4e0d\u4e86\u4eba\u6211\u5728\u6709\u4ed6' \
            u'\u8fd9\u4e2d\u5927\u6765\u4e0a\u56fd'
FONT_EXT = ('.ttf', '.otf', '.tte', '.ote', '.ttc', '.otc', '.woff', '.woff2')


def _bootstrap():
    here = os.path.dirname(os.path.abspath(__file__))
    for rel in (('..', 'vendor'), ('..', '..', 'vendor'), ('vendor',)):
        p = os.path.abspath(os.path.join(here, *rel))
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)
    try:
        global TTFont, TTCollection
        from fontTools.ttLib import TTFont, TTCollection  # noqa: F401
        return True
    except Exception:
        return False


OK_LIB = _bootstrap()


def err(msg):
    sys.stdout.write('ERR\t%s\n' % msg)
    return 1


def sniff(path):
    try:
        f = open(path, 'rb')
        try:
            m = f.read(4)
        finally:
            f.close()
    except Exception:
        return 'unknown'
    if m == b'ttcf':
        return 'ttc'
    if m == b'wOFF':
        return 'woff'
    if m == b'wOF2':
        return 'woff2'
    if m in (b'\x00\x01\x00\x00', b'OTTO', b'true', b'typ1'):
        return 'sfnt'
    return 'unknown'


def _names(font, ids):
    got = []
    try:
        records = font['name'].names
    except Exception:
        return got
    for rec in records:
        if rec.nameID not in ids:
            continue
        try:
            v = rec.toUnicode()
        except Exception:
            try:
                if rec.platformID == 3:
                    v = rec.string.decode('utf-16-be', 'ignore')
                else:
                    v = rec.string.decode('latin-1', 'ignore')
            except Exception:
                continue
        v = (v or '').strip()
        if not v:
            continue
        prio = 0 if (rec.platformID == 3 and rec.langID == 0x409) else 1
        got.append((prio, rec.nameID, v))
    got.sort(key=lambda x: (x[0], x[1]))
    out = []
    for _p, _i, v in got:
        if v not in out:
            out.append(v)
    return out


def family_list(font):
    v = _names(font, (16,))
    if not v:
        v = _names(font, (1,))
    return v[:3]


def style_of(font):
    v = _names(font, (17,))
    if not v:
        v = _names(font, (2,))
    return v[0] if v else ''


def cjk_ratio(font):
    best = None
    try:
        best = font.getBestCmap()
    except Exception:
        best = None
    if not best:
        try:
            for t in font['cmap'].tables:
                if getattr(t, 'isUnicode', lambda: False)():
                    best = t.cmap
                    break
        except Exception:
            best = None
    if not best:
        return 0.0
    hit = 0
    for ch in CJK_PROBE:
        if ord(ch) in best:
            hit += 1
    return float(hit) / len(CJK_PROBE)


def info(font):
    fams = family_list(font)
    ratio = cjk_ratio(font)
    return (', '.join(fams) if fams else '', style_of(font), 1 if ratio >= 0.8 else 0)


def slug(s):
    s = re.sub(u'[^0-9A-Za-z._\\-\u4e00-\u9fff]+', '', s or '')
    return s[:48]


def cmd_list(d):
    if not os.path.isdir(d):
        return err('目录不存在: %s' % d)
    try:
        names = sorted(os.listdir(d))
    except Exception as e:
        return err('目录不可读: %r' % (e,))
    for name in names:
        p = os.path.join(d, name)
        if not os.path.isfile(p) or not name.lower().endswith(FONT_EXT):
            continue
        try:
            sz = os.path.getsize(p)
            mt = time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(p)))
        except Exception:
            sz, mt = 0, ''
        fam, sty, zh = '?', '', 0
        if OK_LIB:
            kind = sniff(p)
            try:
                if kind == 'ttc':
                    coll = TTCollection(p, lazy=True)
                    fams = []
                    for f in coll.fonts:
                        for x in family_list(f)[:1]:
                            if x not in fams:
                                fams.append(x)
                    fam = ', '.join(fams[:4]) if fams else '?'
                    sty = style_of(coll.fonts[0]) if coll.fonts else ''
                    zh = 1 if any(cjk_ratio(f) >= 0.8 for f in coll.fonts) else 0
                    coll.close()
                elif kind in ('sfnt', 'woff'):
                    f = TTFont(p, lazy=True)
                    fam, sty, zh = info(f)
                    f.close()
                    fam = fam or '?'
            except Exception:
                pass
        sys.stdout.write('%s\t%s\t%s\t%s\t%s\t%s\n' % (name, fam, sz, mt, zh, sty))
    return 0


def cmd_conv(src, outdir, origname):
    if not OK_LIB:
        return err('内置字体工具缺失，无法转换（请重装本应用）')
    kind = sniff(src)
    if kind == 'unknown':
        return err('无法识别的字体文件（不是 ttf/otf/ttc/woff 结构）')
    if kind == 'woff2':
        return err('woff2 是网页专用压缩格式，本应用不收；请先导出成 ttf 或 otf')
    try:
        os.makedirs(outdir)
    except Exception:
        if not os.path.isdir(outdir):
            return err('临时目录不可写')

    origbase = os.path.basename(origname or src)
    stem = slug(os.path.splitext(origbase)[0]) or 'font'
    faces = []
    try:
        if kind == 'ttc':
            coll = TTCollection(src, lazy=False)
            faces = list(coll.fonts)
        else:
            f = TTFont(src, lazy=False)
            if kind == 'woff':
                f.flavor = None
            faces = [f]
    except Exception as e:
        return err('字体解析失败：%s' % (str(e)[:80],))
    if not faces:
        return err('字体解析失败：集合里没有可用字面')

    good = 0
    errs = []
    for i, font in enumerate(faces):
        try:
            fams = family_list(font)
            if not fams:
                errs.append('字面%d 没有族名' % (i + 1))
                continue
            ext = '.otf' if 'CFF ' in font else '.ttf'
            if kind == 'ttc':
                out = '%s-%d-%s%s' % (stem, i + 1, slug(fams[0]) or 'face', ext)
            elif kind == 'woff':
                out = '%s%s' % (stem, ext)
            else:
                out = origbase
            dst = os.path.join(outdir, out)
            if kind == 'sfnt':
                f1 = open(src, 'rb')
                try:
                    data = f1.read()
                finally:
                    f1.close()
                f2 = open(dst, 'wb')
                try:
                    f2.write(data)
                finally:
                    f2.close()
            else:
                font.save(dst, reorderTables=True)
            if not os.path.isfile(dst) or os.path.getsize(dst) == 0:
                errs.append('%s 写出为空' % out)
                continue
            # 自检：能重新打开、有族名、cmap 非空
            chk = TTFont(dst, lazy=True)
            chk_fams, chk_style, chk_zh = info(chk)
            try:
                chk_cmap = len(chk.getBestCmap() or {})
            except Exception:
                chk_cmap = 0
            chk.close()
            if not chk_fams or chk_cmap < 8:
                errs.append('%s 结构不完整' % out)
                try:
                    os.unlink(dst)
                except Exception:
                    pass
                continue
            sys.stdout.write('OK\t%s\t%s\t%s\t%s\n'
                             % (out, chk_fams, chk_style, chk_zh))
            good += 1
        except Exception as e:
            errs.append('字面%d 转换失败：%s' % (i + 1, str(e)[:60]))
    if not good:
        return err('；'.join(errs[:3]) if errs else '转换失败')
    if errs:
        sys.stdout.write('NOTE\t%s\n' % '；'.join(errs[:3]))
    return 0


def main(argv):
    if len(argv) < 2:
        return err('用法: fontconv.py list <dir> | conv <src> <outdir> <name>')
    cmd = argv[1]
    if cmd == 'list':
        return cmd_list(argv[2] if len(argv) > 2 else '')
    if cmd == 'conv':
        if len(argv) < 4:
            return err('用法: fontconv.py conv <src> <outdir> [name]')
        return cmd_conv(argv[2], argv[3], argv[4] if len(argv) > 4 else '')
    if cmd == 'selfcheck':
        sys.stdout.write('fontTools=%s\n' % ('ok' if OK_LIB else 'missing'))
        return 0 if OK_LIB else 1
    return err('未知子命令: %s' % cmd)


if __name__ == '__main__':
    sys.exit(main(sys.argv))
