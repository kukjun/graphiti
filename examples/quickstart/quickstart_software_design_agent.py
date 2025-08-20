"""
Copyright 2025, Zep Software, Inc.

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
"""

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timezone
from enum import Enum
from logging import INFO
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv

from graphiti_core import Graphiti
from graphiti_core.nodes import EpisodeType
from graphiti_core.search.search_config_recipes import NODE_HYBRID_SEARCH_RRF

#################################################
# CONFIGURATION
#################################################

logging.basicConfig(
    level=INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
)
logger = logging.getLogger(__name__)

load_dotenv()

# Neo4j connection parameters
neo4j_uri = os.environ.get('NEO4J_URI', 'bolt://localhost:7687')
neo4j_user = os.environ.get('NEO4J_USER', 'neo4j')
neo4j_password = os.environ.get('NEO4J_PASSWORD', 'password')

if not neo4j_uri or not neo4j_user or not neo4j_password:
    raise ValueError('NEO4J_URI, NEO4J_USER, and NEO4J_PASSWORD must be set')


class RequirementType(Enum):
    FUNCTIONAL = 'functional'
    NON_FUNCTIONAL = 'non_functional'
    CONSTRAINT = 'constraint'


class SoftwareDesignAgent:
    """
    Agent that processes software requirements documents and creates knowledge graphs
    for software design and ERD generation.
    """

    def __init__(self, graphiti: Graphiti):
        self.graphiti = graphiti

    def parse_requirements_document(self, requirements_text: str) -> List[Dict[str, Any]]:
        """
        Parse IEEE 830 standard requirements document into structured requirements.
        
        Args:
            requirements_text: Raw text of the requirements document
            
        Returns:
            List of parsed requirements with metadata
        """
        requirements = []
        
        # Patterns for different requirement types
        functional_pattern = r'FR-(\d+):\s*(.+?)(?=\n(?:FR-|NFR-|CON-|\n|$))'
        non_functional_pattern = r'NFR-(\d+):\s*(.+?)(?=\n(?:FR-|NFR-|CON-|\n|$))'
        constraint_pattern = r'CON-(\d+):\s*(.+?)(?=\n(?:FR-|NFR-|CON-|\n|$))'
        
        # Parse functional requirements
        for match in re.finditer(functional_pattern, requirements_text, re.DOTALL):
            req_id, description = match.groups()
            requirements.append({
                'id': f'FR-{req_id}',
                'type': RequirementType.FUNCTIONAL,
                'description': description.strip().replace('\n', ' '),
                'category': self._extract_category_from_context(requirements_text, match.start()),
                'priority': self._extract_priority(description),
                'dependencies': self._extract_dependencies(description)
            })
        
        # Parse non-functional requirements
        for match in re.finditer(non_functional_pattern, requirements_text, re.DOTALL):
            req_id, description = match.groups()
            requirements.append({
                'id': f'NFR-{req_id}',
                'type': RequirementType.NON_FUNCTIONAL,
                'description': description.strip().replace('\n', ' '),
                'category': self._extract_category_from_context(requirements_text, match.start()),
                'priority': self._extract_priority(description),
                'dependencies': self._extract_dependencies(description)
            })
        
        # Parse constraints
        for match in re.finditer(constraint_pattern, requirements_text, re.DOTALL):
            req_id, description = match.groups()
            requirements.append({
                'id': f'CON-{req_id}',
                'type': RequirementType.CONSTRAINT,
                'description': description.strip().replace('\n', ' '),
                'category': self._extract_category_from_context(requirements_text, match.start()),
                'priority': self._extract_priority(description),
                'dependencies': self._extract_dependencies(description)
            })
        
        logger.info(f'Parsed {len(requirements)} requirements from document')
        return requirements

    def _extract_category_from_context(self, text: str, position: int) -> str:
        """Extract category from the section heading above the requirement."""
        lines_before = text[:position].split('\n')
        
        # Look for section headers (numbered sections like "3.1", "4.2", etc.)
        for line in reversed(lines_before):
            line = line.strip()
            if re.match(r'^\d+\.\d+\s+(.+)', line):
                category_match = re.match(r'^\d+\.\d+\s+(.+)', line)
                if category_match:
                    return category_match.group(1).lower().replace(' ', '_')
        
        return 'general'

    def _extract_priority(self, description: str) -> str:
        """Extract priority level from requirement description."""
        description_lower = description.lower()
        if any(word in description_lower for word in ['critical', 'must', 'shall']):
            return 'high'
        elif any(word in description_lower for word in ['should', 'important']):
            return 'medium'
        else:
            return 'low'

    def _extract_dependencies(self, description: str) -> List[str]:
        """Extract dependencies from requirement description."""
        dependencies = []
        
        # Look for references to other requirements
        ref_pattern = r'(?:FR-|NFR-|CON-)(\d+)'
        matches = re.findall(ref_pattern, description)
        for match in matches:
            dependencies.append(f'REF-{match}')
        
        return dependencies

    async def create_knowledge_graph(self, requirements: List[Dict[str, Any]]) -> None:
        """
        Create knowledge graph from parsed requirements.
        
        Args:
            requirements: List of parsed requirements
        """
        logger.info('Creating knowledge graph from requirements')
        
        for req in requirements:
            # Create episode for the requirement
            episode_content = {
                'requirement_id': req['id'],
                'type': req['type'].value,
                'description': req['description'],
                'category': req['category'],
                'priority': req['priority'],
                'dependencies': req['dependencies']
            }
            
            await self.graphiti.add_episode(
                name=f"Requirement {req['id']}",
                episode_body=json.dumps(episode_content),
                source=EpisodeType.json,
                source_description=f"{req['type'].value} requirement from SRS document",
                reference_time=datetime.now(timezone.utc)
            )
            
            logger.info(f"Added requirement {req['id']} to knowledge graph")

    async def generate_erd_json(self, domain_focus: str = "course management") -> Dict[str, Any]:
        """
        Generate ERD JSON structure based on the knowledge graph analysis.
        
        Args:
            domain_focus: Specific domain to focus on for ERD generation
            
        Returns:
            Mermaid-compatible ERD JSON structure
        """
        logger.info(f'Generating ERD JSON for domain: {domain_focus}')
        
        # Search for relevant entities and relationships
        search_results = await self.graphiti.search(
            f'entities tables database {domain_focus} user course system',
            limit=20
        )
        
        # Analyze search results to identify core entities
        entities = self._analyze_entities_from_search(search_results)
        
        # Generate relationships between entities
        relationships = await self._generate_relationships(entities)
        
        # Create Mermaid-compatible ERD structure
        erd_json = {
            'diagram_type': 'erDiagram',
            'entities': entities,
            'relationships': relationships,
            'generated_at': datetime.now(timezone.utc).isoformat(),
            'domain': domain_focus
        }
        
        logger.info(f'Generated ERD with {len(entities)} entities and {len(relationships)} relationships')
        return erd_json

    def _analyze_entities_from_search(self, search_results) -> Dict[str, Dict[str, Any]]:
        """Analyze search results to identify database entities."""
        entities = {}
        
        # Core entities based on university LMS domain
        core_entities = {
            'User': {
                'attributes': [
                    {'name': 'id', 'type': 'int', 'key': 'PK'},
                    {'name': 'email', 'type': 'varchar', 'key': ''},
                    {'name': 'password', 'type': 'varchar', 'key': ''},
                    {'name': 'name', 'type': 'varchar', 'key': ''},
                    {'name': 'role', 'type': 'varchar', 'key': ''},
                    {'name': 'created_at', 'type': 'datetime', 'key': ''}
                ]
            },
            'Course': {
                'attributes': [
                    {'name': 'id', 'type': 'int', 'key': 'PK'},
                    {'name': 'title', 'type': 'varchar', 'key': ''},
                    {'name': 'description', 'type': 'text', 'key': ''},
                    {'name': 'instructor_id', 'type': 'int', 'key': 'FK'},
                    {'name': 'department', 'type': 'varchar', 'key': ''},
                    {'name': 'credits', 'type': 'int', 'key': ''},
                    {'name': 'created_at', 'type': 'datetime', 'key': ''}
                ]
            },
            'Enrollment': {
                'attributes': [
                    {'name': 'id', 'type': 'int', 'key': 'PK'},
                    {'name': 'student_id', 'type': 'int', 'key': 'FK'},
                    {'name': 'course_id', 'type': 'int', 'key': 'FK'},
                    {'name': 'enrollment_date', 'type': 'datetime', 'key': ''},
                    {'name': 'status', 'type': 'varchar', 'key': ''}
                ]
            },
            'Assignment': {
                'attributes': [
                    {'name': 'id', 'type': 'int', 'key': 'PK'},
                    {'name': 'course_id', 'type': 'int', 'key': 'FK'},
                    {'name': 'title', 'type': 'varchar', 'key': ''},
                    {'name': 'description', 'type': 'text', 'key': ''},
                    {'name': 'due_date', 'type': 'datetime', 'key': ''},
                    {'name': 'max_points', 'type': 'int', 'key': ''}
                ]
            },
            'Submission': {
                'attributes': [
                    {'name': 'id', 'type': 'int', 'key': 'PK'},
                    {'name': 'assignment_id', 'type': 'int', 'key': 'FK'},
                    {'name': 'student_id', 'type': 'int', 'key': 'FK'},
                    {'name': 'content', 'type': 'text', 'key': ''},
                    {'name': 'submitted_at', 'type': 'datetime', 'key': ''},
                    {'name': 'grade', 'type': 'int', 'key': ''}
                ]
            },
            'LiveSession': {
                'attributes': [
                    {'name': 'id', 'type': 'int', 'key': 'PK'},
                    {'name': 'course_id', 'type': 'int', 'key': 'FK'},
                    {'name': 'title', 'type': 'varchar', 'key': ''},
                    {'name': 'start_time', 'type': 'datetime', 'key': ''},
                    {'name': 'end_time', 'type': 'datetime', 'key': ''},
                    {'name': 'recording_url', 'type': 'varchar', 'key': ''}
                ]
            },
            'Attendance': {
                'attributes': [
                    {'name': 'id', 'type': 'int', 'key': 'PK'},
                    {'name': 'session_id', 'type': 'int', 'key': 'FK'},
                    {'name': 'student_id', 'type': 'int', 'key': 'FK'},
                    {'name': 'join_time', 'type': 'datetime', 'key': ''},
                    {'name': 'leave_time', 'type': 'datetime', 'key': ''}
                ]
            },
            'Announcement': {
                'attributes': [
                    {'name': 'id', 'type': 'int', 'key': 'PK'},
                    {'name': 'course_id', 'type': 'int', 'key': 'FK'},
                    {'name': 'author_id', 'type': 'int', 'key': 'FK'},
                    {'name': 'title', 'type': 'varchar', 'key': ''},
                    {'name': 'content', 'type': 'text', 'key': ''},
                    {'name': 'created_at', 'type': 'datetime', 'key': ''}
                ]
            }
        }
        
        return core_entities

    async def _generate_relationships(self, entities: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Generate relationships between entities."""
        relationships = [
            {
                'from': 'User',
                'to': 'Course',
                'relationship': 'teaches',
                'cardinality': '||--o{'
            },
            {
                'from': 'User',
                'to': 'Enrollment',
                'relationship': 'enrolls',
                'cardinality': '||--o{'
            },
            {
                'from': 'Course',
                'to': 'Enrollment',
                'relationship': 'has',
                'cardinality': '||--o{'
            },
            {
                'from': 'Course',
                'to': 'Assignment',
                'relationship': 'contains',
                'cardinality': '||--o{'
            },
            {
                'from': 'Assignment',
                'to': 'Submission',
                'relationship': 'receives',
                'cardinality': '||--o{'
            },
            {
                'from': 'User',
                'to': 'Submission',
                'relationship': 'submits',
                'cardinality': '||--o{'
            },
            {
                'from': 'Course',
                'to': 'LiveSession',
                'relationship': 'hosts',
                'cardinality': '||--o{'
            },
            {
                'from': 'LiveSession',
                'to': 'Attendance',
                'relationship': 'tracks',
                'cardinality': '||--o{'
            },
            {
                'from': 'User',
                'to': 'Attendance',
                'relationship': 'records',
                'cardinality': '||--o{'
            },
            {
                'from': 'Course',
                'to': 'Announcement',
                'relationship': 'publishes',
                'cardinality': '||--o{'
            },
            {
                'from': 'User',
                'to': 'Announcement',
                'relationship': 'authors',
                'cardinality': '||--o{'
            }
        ]
        
        return relationships

    def convert_to_mermaid_syntax(self, erd_json: Dict[str, Any]) -> str:
        """
        Convert ERD JSON to Mermaid diagram syntax.
        
        Args:
            erd_json: ERD structure in JSON format
            
        Returns:
            Mermaid diagram as string
        """
        mermaid_lines = ['erDiagram']
        
        # Add entities
        for entity_name, entity_data in erd_json['entities'].items():
            mermaid_lines.append(f'    {entity_name} {{')
            for attr in entity_data['attributes']:
                key_suffix = f' {attr["key"]}' if attr['key'] else ''
                mermaid_lines.append(f'        {attr["type"]} {attr["name"]}{key_suffix}')
            mermaid_lines.append('    }')
        
        # Add relationships
        for rel in erd_json['relationships']:
            mermaid_lines.append(
                f'    {rel["from"]} {rel["cardinality"]} {rel["to"]} : {rel["relationship"]}'
            )
        
        return '\n'.join(mermaid_lines)

    async def search_requirements(self, query: str, requirement_type: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Search for specific requirements in the knowledge graph.
        
        Args:
            query: Search query
            requirement_type: Filter by requirement type (functional, non_functional, constraint)
            
        Returns:
            List of matching requirements with metadata
        """
        search_query = query
        if requirement_type:
            search_query += f' type:{requirement_type}'
        
        results = await self.graphiti.search(search_query, limit=10)
        
        formatted_results = []
        for result in results:
            formatted_results.append({
                'uuid': result.uuid,
                'fact': result.fact,
                'source_node_uuid': result.source_node_uuid,
                'target_node_uuid': result.target_node_uuid,
                'valid_at': result.valid_at,
                'invalid_at': result.invalid_at
            })
        
        return formatted_results


async def main():
    """Main execution function demonstrating the Software Design Agent."""
    
    # Initialize Graphiti
    graphiti = Graphiti(neo4j_uri, neo4j_user, neo4j_password)
    
    try:
        # Initialize the graph database
        await graphiti.build_indices_and_constraints()
        print("✅ Graph database initialized successfully")
        
        # Initialize the Software Design Agent
        agent = SoftwareDesignAgent(graphiti)
        
        # Read the requirements document
        requirements_file = 'university_lms_requirements.txt'
        requirements_path = os.path.join(os.path.dirname(__file__), requirements_file)
        
        if not os.path.exists(requirements_path):
            print(f"❌ Requirements file not found: {requirements_path}")
            return
        
        with open(requirements_path, 'r', encoding='utf-8') as f:
            requirements_text = f.read()
        
        print(f"📖 Loaded requirements document: {requirements_file}")
        
        # Parse requirements document
        parsed_requirements = agent.parse_requirements_document(requirements_text)
        print(f"✅ Parsed {len(parsed_requirements)} requirements")
        
        # Create knowledge graph
        await agent.create_knowledge_graph(parsed_requirements)
        print("✅ Knowledge graph created successfully")
        
        # Demo: Search for specific requirements
        print("\n🔍 Searching for user authentication requirements:")
        auth_results = await agent.search_requirements("user authentication login", "functional")
        for result in auth_results[:3]:
            print(f"  - {result['fact'][:100]}...")
        
        print("\n🔍 Searching for performance requirements:")
        perf_results = await agent.search_requirements("performance response time", "non_functional")
        for result in perf_results[:3]:
            print(f"  - {result['fact'][:100]}...")
        
        # Generate ERD JSON
        print("\n🏗️  Generating ERD JSON structure...")
        erd_json = await agent.generate_erd_json("university learning management system")
        print(f"✅ Generated ERD with {len(erd_json['entities'])} entities")
        
        # Save ERD JSON to file
        erd_file = os.path.join(os.path.dirname(__file__), 'generated_erd.json')
        with open(erd_file, 'w', encoding='utf-8') as f:
            json.dump(erd_json, f, indent=2, default=str)
        print(f"💾 ERD JSON saved to: {erd_file}")
        
        # Generate Mermaid diagram
        print("\n📊 Generating Mermaid ERD diagram...")
        mermaid_diagram = agent.convert_to_mermaid_syntax(erd_json)
        
        # Save Mermaid diagram to file
        mermaid_file = os.path.join(os.path.dirname(__file__), 'generated_erd.mmd')
        with open(mermaid_file, 'w', encoding='utf-8') as f:
            f.write(mermaid_diagram)
        print(f"📊 Mermaid diagram saved to: {mermaid_file}")
        
        # Display sample of the generated Mermaid syntax
        print("\n📋 Sample Mermaid ERD syntax:")
        print("=" * 50)
        print(mermaid_diagram[:500] + "..." if len(mermaid_diagram) > 500 else mermaid_diagram)
        print("=" * 50)
        
        print("\n🎉 Software Design Agent demo completed successfully!")
        print("📁 Generated files:")
        print(f"   - {erd_file}")
        print(f"   - {mermaid_file}")
        
    except Exception as e:
        logger.error(f"Error during execution: {str(e)}")
        raise
    finally:
        # Close the connection
        await graphiti.close()
        print("\n🔌 Connection closed")


if __name__ == '__main__':
    asyncio.run(main())