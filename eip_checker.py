"""
Elastic IP checker for identifying unassociated IPs.
"""

import os
import logging
from typing import Dict, List, Any, Optional
import boto3
from botocore.exceptions import ClientError, BotoCoreError


class EIPChecker:
    """Checker for Elastic IPs."""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.ec2_clients = {}
        
        # Cost estimates (per hour, USD)
        self.eip_cost = 0.005  # $0.005 per hour for unassociated EIPs
        self.eip_associated_cost = 0.0  # Free when associated with running instance
    
    def _get_ec2_client(self, region: str):
        """Get or create EC2 client for specified region."""
        if region not in self.ec2_clients:
            self.ec2_clients[region] = boto3.client('ec2', region_name=region)
        return self.ec2_clients[region]
    
    def _should_ignore_eip(self, tags: List[Dict[str, str]]) -> bool:
        """Check if Elastic IP should be ignored based on tags."""
        if not tags:
            return False
            
        tag_dict = {tag['Key'].lower(): tag['Value'].lower() for tag in tags}
        
        # Ignore EIPs with specific tags
        ignore_tags = os.getenv('IGNORE_TAGS', 'production,critical,do-not-release').split(',')
        
        for ignore_tag in ignore_tags:
            ignore_tag = ignore_tag.strip().lower()
            for key, value in tag_dict.items():
                if ignore_tag in key or ignore_tag in value:
                    return True
        
        return False
    
    def check_elastic_ips(self, region: str) -> List[Dict[str, Any]]:
        """
        Check all Elastic IPs in the specified region.
        
        Args:
            region: AWS region to check
            
        Returns:
            List of dictionaries containing EIP analysis results
        """
        try:
            client = self._get_ec2_client(region)
            
            # Get all addresses
            response = client.describe_addresses()
            
            results = []
            
            for address in response['Addresses']:
                result = self._analyze_elastic_ip(address, region)
                if result:
                    results.append(result)
            
            self.logger.info(f"Analyzed {len(results)} Elastic IPs in {region}")
            return results
            
        except (ClientError, BotoCoreError) as e:
            self.logger.error(f"Error checking Elastic IPs in {region}: {str(e)}")
            return []
    
    def _analyze_elastic_ip(self, address: Dict[str, Any], region: str) -> Optional[Dict[str, Any]]:
        """Analyze a single Elastic IP."""
        allocation_id = address.get('AllocationId')
        public_ip = address.get('PublicIp')
        domain = address.get('Domain', 'vpc')
        tags = address.get('Tags', [])
        
        # Check if EIP should be ignored
        if self._should_ignore_eip(tags):
            self.logger.debug(f"Ignoring EIP {public_ip} due to tags")
            return None
        
        result = {
            'resource_id': allocation_id or public_ip,
            'resource_type': 'elastic_ip',
            'region': region,
            'public_ip': public_ip,
            'private_ip': address.get('PrivateIpAddress'),
            'domain': domain,
            'tags': {tag['Key']: tag['Value'] for tag in tags},
            'status': 'active',
            'reason': '',
            'estimated_monthly_cost': 0.0,
            'associated_resource': None,
            'association_id': None
        }
        
        # Check association status
        association_id = address.get('AssociationId')
        instance_id = address.get('InstanceId')
        network_interface_id = address.get('NetworkInterfaceId')
        
        if association_id and (instance_id or network_interface_id):
            result['associated_resource'] = instance_id or network_interface_id
            result['association_id'] = association_id
            
            # Check if associated resource is running
            if instance_id:
                try:
                    client = self._get_ec2_client(region)
                    instance_response = client.describe_instances(InstanceIds=[instance_id])
                    
                    if instance_response['Reservations']:
                        instance_state = instance_response['Reservations'][0]['Instances'][0]['State']['Name']
                        
                        if instance_state == 'running':
                            result['status'] = 'active'
                            result['reason'] = f'Associated with running instance {instance_id}'
                            result['estimated_monthly_cost'] = 0.0  # Free when associated
                        elif instance_state == 'stopped':
                            result['status'] = 'unused'
                            result['reason'] = f'Associated with stopped instance {instance_id}'
                            result['estimated_monthly_cost'] = self.eip_cost * 24 * 30  # Charged when instance is stopped
                        elif instance_state == 'terminated':
                            result['status'] = 'unused'
                            result['reason'] = f'Associated with terminated instance {instance_id}'
                            result['estimated_monthly_cost'] = self.eip_cost * 24 * 30
                
                except (ClientError, BotoCoreError) as e:
                    self.logger.warning(f"Could not check instance state for EIP {public_ip}: {str(e)}")
                    result['status'] = 'underutilized'
                    result['reason'] = f'Associated with instance {instance_id} (unable to verify state)'
                    result['estimated_monthly_cost'] = self.eip_cost * 24 * 30
            
            elif network_interface_id:
                # Check network interface status
                try:
                    client = self._get_ec2_client(region)
                    interface_response = client.describe_network_interfaces(
                        NetworkInterfaceIds=[network_interface_id]
                    )
                    
                    if interface_response['NetworkInterfaces']:
                        interface = interface_response['NetworkInterfaces'][0]
                        attachment = interface.get('Attachment')
                        
                        if attachment and attachment.get('Status') == 'attached':
                            result['status'] = 'active'
                            result['reason'] = f'Associated with attached network interface {network_interface_id}'
                            result['estimated_monthly_cost'] = 0.0  # Free when attached
                        else:
                            result['status'] = 'unused'
                            result['reason'] = f'Associated with detached network interface {network_interface_id}'
                            result['estimated_monthly_cost'] = self.eip_cost * 24 * 30
                
                except (ClientError, BotoCoreError) as e:
                    self.logger.warning(f"Could not check network interface state for EIP {public_ip}: {str(e)}")
                    result['status'] = 'underutilized'
                    result['reason'] = f'Associated with network interface {network_interface_id} (unable to verify state)'
                    result['estimated_monthly_cost'] = self.eip_cost * 24 * 30
        
        else:
            # Unassociated EIP
            result['status'] = 'unused'
            result['reason'] = 'Elastic IP is not associated with any resource'
            result['estimated_monthly_cost'] = self.eip_cost * 24 * 30  # Charged when unassociated
        
        return result
    
    def get_eip_details(self, allocation_id: str, region: str) -> Optional[Dict[str, Any]]:
        """Get detailed information about a specific Elastic IP."""
        try:
            client = self._get_ec2_client(region)
            
            response = client.describe_addresses(AllocationIds=[allocation_id])
            
            if not response['Addresses']:
                return None
            
            address = response['Addresses'][0]
            return self._analyze_elastic_ip(address, region)
            
        except (ClientError, BotoCoreError) as e:
            self.logger.error(f"Error getting details for EIP {allocation_id}: {str(e)}")
            return None
    
    def release_unused_eips(self, region: str, dry_run: bool = True) -> List[str]:
        """
        Release unused Elastic IPs (for automated cleanup).
        
        Args:
            region: AWS region
            dry_run: If True, only report what would be released
            
        Returns:
            List of EIP allocation IDs that would be/were released
        """
        eips = self.check_elastic_ips(region)
        released_eips = []
        
        for eip in eips:
            if eip['status'] == 'unused' and not eip['associated_resource']:
                allocation_id = eip['resource_id']
                
                if dry_run:
                    self.logger.info(f"DRY RUN: Would release EIP {allocation_id} ({eip['public_ip']})")
                    released_eips.append(allocation_id)
                else:
                    try:
                        client = self._get_ec2_client(region)
                        client.release_address(AllocationId=allocation_id)
                        self.logger.info(f"Released EIP {allocation_id} ({eip['public_ip']})")
                        released_eips.append(allocation_id)
                    except (ClientError, BotoCoreError) as e:
                        self.logger.error(f"Failed to release EIP {allocation_id}: {str(e)}")
        
        return released_eips
    
    def get_eip_usage_summary(self, region: str) -> Dict[str, Any]:
        """Get a summary of EIP usage in the region."""
        eips = self.check_elastic_ips(region)
        
        summary = {
            'total_eips': len(eips),
            'associated': len([eip for eip in eips if eip['associated_resource']]),
            'unassociated': len([eip for eip in eips if not eip['associated_resource']]),
            'unused': len([eip for eip in eips if eip['status'] == 'unused']),
            'underutilized': len([eip for eip in eips if eip['status'] == 'underutilized']),
            'active': len([eip for eip in eips if eip['status'] == 'active']),
            'estimated_monthly_cost': sum(eip['estimated_monthly_cost'] for eip in eips),
            'potential_savings': sum(eip['estimated_monthly_cost'] for eip in eips if eip['status'] in ['unused', 'underutilized'])
        }
        
        return summary
