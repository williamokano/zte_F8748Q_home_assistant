"""Parsing of the router's XML replies."""

from xml.etree import ElementTree

from .models import RouterError, SessionLost

# Object name to its instances, each a map of fields.
type Objects = dict[str, list[dict[str, str]]]


def parse_xml(text: str) -> ElementTree.Element:
    """Parse a reply. The router answers with a web page when nobody is logged in."""
    try:
        return ElementTree.fromstring(text)
    except ElementTree.ParseError as err:
        raise SessionLost("the router gave no access, probably because someone else is logged in") from err


def parse_objects(text: str) -> Objects:
    """Return the objects in a reply, or raise the error that it reports."""
    root = parse_xml(text)
    if (status := root.findtext("IF_ERRORSTR")) != "SUCC":
        raise RouterError(f"router error {status!r} (parameter {root.findtext('IF_ERRORPARAM')!r})")
    objects: Objects = {}
    for element in root:
        for instance in element.iterfind("Instance"):
            fields: dict[str, str] = {}
            name = ""
            for child in instance:
                if child.tag == "ParaName":
                    name = child.text or ""
                elif child.tag == "ParaValue":
                    fields[name] = child.text or ""
            objects.setdefault(element.tag, []).append(fields)
    return objects


def find(objects: Objects, name: str, instance_id: str) -> dict[str, str]:
    """Return the instance with this ID, or an empty one."""
    return next((i for i in objects.get(name, []) if i.get("_InstID") == instance_id), {})
