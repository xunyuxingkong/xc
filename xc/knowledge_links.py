"""Resolve links against an indexed, permission-filtered knowledge snapshot."""
import posixpath
import re


def build_links(nodes, redirects):
    forward, backward, _ = index_links(nodes, redirects)
    return forward, backward


def index_links(nodes, redirects):
    by_id = {item['meta']['id']: item for item in nodes}
    names, paths = {}, {}

    def add(mapping, key, identifier):
        if key:
            mapping.setdefault(key, set()).add(identifier)

    for identifier, item in by_id.items():
        meta = item['meta']
        for name in (meta['title'], *meta.get('aliases', [])):
            add(names, name, identifier)
        relative = item['path'].removeprefix('knowledge/')
        add(paths, relative.removesuffix('.md'), identifier)

    def redirect(identifier):
        seen = set()
        while identifier in redirects and identifier not in seen:
            seen.add(identifier)
            identifier = redirects[identifier]
        return identifier if identifier in by_id else None

    def resolve(target, source):
        target = target.split('|', 1)[0].split('#', 1)[0].strip().removesuffix('.md')
        if not target or '\\' in target or ':' in target:
            return None
        identifier = redirect(target)
        if identifier:
            return identifier
        if '/' in target:
            base = posixpath.dirname(source['path'].removeprefix('knowledge/'))
            matches = set()
            for candidate in (posixpath.normpath(target.lstrip('/')),
                              posixpath.normpath(posixpath.join(base, target))):
                if candidate != '..' and not candidate.startswith('../'):
                    matches.update(paths.get(candidate, ()))
        else:
            matches = names.get(target, set())
        return next(iter(matches)) if len(matches) == 1 else None

    forward = {}
    backward = {identifier: set() for identifier in by_id}
    for identifier, item in by_id.items():
        meta = item['meta']
        links = meta.get('related_nodes', []) + meta.get('prerequisites', [])
        links += re.findall(r'\[\[([^\]]+)\]\]', item['body'])
        forward[identifier] = {resolved for target in links if (resolved := resolve(target, item))}
        for target in forward[identifier]:
            backward[target].add(identifier)
    def resolve_from(identifier, target):
        source = by_id.get(identifier)
        return resolve(target.removeprefix('xc-node:'), source) if source else None

    return forward, backward, resolve_from
